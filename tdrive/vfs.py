"""Platform-neutral virtual filesystem over Store.

Reads of committed files are ranged cloud reads. Writes go to a staged file that is
journaled in SQLite and uploaded in the background; staged data is only removed
after its manifest is committed. Paths are 'a/b.txt' ('' is the root)."""
from __future__ import annotations
import errno, hashlib, json, logging, os, shutil, threading, time, uuid
from pathlib import Path
from .store import Paused, Store

log = logging.getLogger("tdrive.vfs")

def fail(code):
    raise OSError(code, os.strerror(code))

class VirtualFS:
    def __init__(self, store: Store, staging, observer=None):
        self.store, self.db = store, store.db
        self.observer = observer
        self.staging = Path(staging); self.staging.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.open_count: dict[str, int] = {}
        self._cache = (-1, {})
        self._index_cache = (None, set(), {""})
        self.ns_version = 0
        self.hydrating: dict[str, threading.Lock] = {}
        self.wake, self.stop_event = threading.Event(), threading.Event()
        self.thread = None
        self.spools: dict[str, dict] = {}  # in-memory active streaming uploads

    # ---- namespace -------------------------------------------------------
    def _files(self):
        if self._cache[0] != self.store.version:
            version = self.store.version
            self._cache = (version, self.store.current())
        return self._cache[1]

    def _pending(self, path):
        rows = self.db.q("SELECT * FROM pending WHERE path=?", path)
        return rows[0] if rows else None

    def _ns(self, sql, *args):
        """Every change to staged files or folders goes through here to expire the index."""
        self.db.x(sql, *args)
        self.ns_version += 1

    def _index(self):
        key = (self.store.version, self.ns_version)
        if self._index_cache[0] != key:
            files = set(self._files()) | {r["path"] for r in self.db.q("SELECT path FROM pending")}
            made = {r["path"] for r in self.db.q("SELECT path FROM dirs")}
            dirs = {""} | made
            for path in files | made:
                parts = path.split("/")[:-1]
                dirs.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
            self._index_cache = (key, files, dirs)
        return self._index_cache

    def _all_files(self):
        return self._index()[1]

    def _dirs(self):
        return self._index()[2]

    def _parent_exists(self, path):
        if path.rpartition("/")[0] not in self._dirs():
            fail(errno.ENOENT)

    def stat(self, path):
        with self.lock:
            p = self._pending(path)
            if p:
                if self._is_spool(p):
                    meta = self._spool_load(p)
                    return {"dir": False, "size": meta.get("size", 0), "mtime": time.time()}
                st = os.stat(p["staged"])
                return {"dir": False, "size": st.st_size, "mtime": st.st_mtime}
            m = self._files().get(path)
            if m:
                return {"dir": False, "size": m["size"], "mtime": m["created_ns"] / 1e9}
            if path in self._dirs():
                return {"dir": True, "size": 0, "mtime": time.time()}
            fail(errno.ENOENT)

    def listdir(self, path):
        with self.lock:
            if path not in self._dirs():
                fail(errno.ENOTDIR if path in self._all_files() else errno.ENOENT)
            prefix = path + "/" if path else ""
            return sorted({p[len(prefix):].split("/")[0] for p in self._all_files() | self._dirs()
                           if p and p.startswith(prefix)})

    def mkdir(self, path):
        with self.lock:
            if path in self._dirs() or path in self._all_files():
                fail(errno.EEXIST)
            self._parent_exists(path)
            self._ns("INSERT INTO dirs VALUES (?)", path)

    def rmdir(self, path):
        with self.lock:
            if self.listdir(path):
                fail(errno.ENOTEMPTY)
            self._ns("DELETE FROM dirs WHERE path=?", path)

    # ---- files -----------------------------------------------------------
    def _ensure_local_space(self, needed=0, purpose="write"):
        import shutil
        free = shutil.disk_usage(self.staging).free
        min_free = 2 * (1 << 30)
        cfg = getattr(self.observer, "cfg", None)
        if cfg is not None:
            min_free = max(min_free, int(cfg.min_free_mb) * (1 << 20))
        if free < needed + min_free:
            fail(errno.ENOSPC)

    # ---- streaming spool (large sequential new files) ---------------------
    def _spool_meta_path(self, staged): return Path(staged + ".json")
    def _spool_buf_path(self, staged): return Path(staged + ".buf")
    def _is_spool(self, row): return bool(row) and str(row.get("staged", "")).endswith(".spool")

    def _spool_load(self, row):
        return json.loads(self._spool_meta_path(row["staged"]).read_text(encoding="utf-8"))

    def _spool_save(self, row, meta):
        self._spool_meta_path(row["staged"]).write_text(json.dumps(meta), encoding="utf-8")

    def _spool_state(self, row):
        sp = self.spools.get(row["path"])
        if sp is not None:
            return sp
        meta = self._spool_load(row)
        # After restart we cannot recover rolling SHA256 state; keep a marker.
        sp = {"meta": meta, "digest": None, "broken": True}
        self.spools[row["path"]] = sp
        return sp

    def _spool_new(self, path, parent, staged):
        state = self.store.stream_prepare(path)
        meta = {"mode":"spool","path":path,"parent":parent,"file_id":state["file_id"],
                "chunk_size":state["chunk_size"],"next_index":0,"size":0,"chunks":[],
                "seq_offset":0}
        Path(staged).write_bytes(b"spool")  # marker so pending row exists on disk
        self._spool_meta_path(staged).write_text(json.dumps(meta), encoding="utf-8")
        self._spool_buf_path(staged).write_bytes(b"")
        self.spools[path] = {"meta": meta, "digest": hashlib.sha256(), "broken": False}

    def _spool_flush_buffer(self, row, final=False):
        sp = self._spool_state(row)
        meta = sp["meta"]
        bufp = self._spool_buf_path(row["staged"])
        data = bufp.read_bytes() if bufp.exists() else b""
        if not data and not final:
            return
        if sp.get("broken"):
            raise OSError(errno.EIO, "Streaming upload state was interrupted; recopy the file")
        chunk_size = meta["chunk_size"]
        while data and (len(data) >= chunk_size or (final and data)):
            take = data[:chunk_size] if len(data) >= chunk_size else data
            data = data[len(take):]
            entry = self.store.upload_stream_block({"file_id": meta["file_id"]}, meta["next_index"], take, meta["path"])
            meta["chunks"].append(entry)
            meta["next_index"] += 1
            self._spool_save(row, meta)
        bufp.write_bytes(data)

    def _spool_append(self, row, block):
        sp = self._spool_state(row)
        if sp.get("broken"):
            raise OSError(errno.EIO, "Streaming upload state was interrupted; recopy the file")
        meta = sp["meta"]
        if meta["seq_offset"] != meta["size"]:
            raise OSError(errno.EIO, "Non-sequential streaming write")
        bufp = self._spool_buf_path(row["staged"])
        with open(bufp, "ab") as f:
            f.write(block)
        sp["digest"].update(block)
        meta["size"] += len(block)
        meta["seq_offset"] = meta["size"]
        self._spool_save(row, meta)
        if bufp.stat().st_size >= meta["chunk_size"]:
            self._spool_flush_buffer(row, final=False)

    def _spool_finalize(self, row):
        sp = self._spool_state(row)
        if sp.get("broken"):
            raise OSError(errno.EIO, "Streaming upload state was interrupted; recopy the file")
        self._spool_flush_buffer(row, final=True)
        meta = sp["meta"]
        digest = sp["digest"].hexdigest()
        manifest = self.store.finalize_stream({"file_id": meta["file_id"], "chunk_size": meta["chunk_size"]},
                                              meta["path"], meta.get("parent"), meta["chunks"], meta["size"], digest)
        # cleanup
        Path(row["staged"]).unlink(missing_ok=True)
        self._spool_meta_path(row["staged"]).unlink(missing_ok=True)
        self._spool_buf_path(row["staged"]).unlink(missing_ok=True)
        self.spools.pop(row["path"], None)
        return manifest

    def _stage(self, path, keep_content=True):
        row = self._pending(path)
        if row:
            return row
        head = self._files().get(path)
        cfg = getattr(self.observer, 'cfg', None)
        streaming = bool(getattr(cfg, 'streaming_upload', False))
        if streaming and (not keep_content) and head is None:
            # New file: stream chunks directly to Telegram (small local buffer only).
            staged = str(self.staging / uuid.uuid4().hex) + ".spool"
            self._spool_new(path, None, staged)
            self._ns("INSERT INTO pending(path,staged,parent) VALUES (?,?,?)", path, staged, None)
            return self._pending(path)
        needed = head["size"] if head and keep_content else 0
        self._ensure_local_space(needed, "stage file")
        staged = str(self.staging / uuid.uuid4().hex)
        if head and keep_content and head["size"]:
            self.store.materialize(head, staged)
        else:
            open(staged, "wb").close()
        self._ns("INSERT INTO pending(path,staged,parent) VALUES (?,?,?)",
                  path, staged, head["rev"] if head else None)
        return self._pending(path)

    def _hydrate(self, path):
        """Download a cloud file for editing without holding the drive-wide lock."""
        while True:
            with self.lock:
                if self._pending(path):
                    return
                head = self._files().get(path)
                guard = self.hydrating.setdefault(path, threading.Lock())
            if not head or not head["size"]:
                return
            with guard:
                with self.lock:
                    if self._pending(path):
                        return
                self._ensure_local_space(head["size"], "open for editing")
                staged = str(self.staging / uuid.uuid4().hex)
                self.store.materialize(head, staged)
                with self.lock:
                    latest = self._files().get(path)
                    if latest and latest["rev"] == head["rev"] and not self._pending(path):
                        self._ns("INSERT INTO pending(path,staged,parent) VALUES (?,?,?)", path, staged, head["rev"])
                        return
                    Path(staged).unlink()  # changed meanwhile: look again

    def create(self, path):
        with self.lock:
            if path in self._dirs():
                fail(errno.EISDIR)
            self._parent_exists(path)
            row = self._stage(path, keep_content=False)
            if not self._is_spool(row):
                os.truncate(row["staged"], 0)
            self.open(path)

    def open(self, path):
        with self.lock:
            self.stat(path)
            self.open_count[path] = self.open_count.get(path, 0) + 1

    def release(self, path):
        with self.lock:
            self.open_count[path] = max(0, self.open_count.get(path, 0) - 1)
        self.wake.set()

    def read(self, path, size, offset):
        with self.lock:
            p = self._pending(path)
            if p:
                if self._is_spool(p):
                    # Streaming upload keeps only a small buffer; random readback before finalize is unsupported.
                    buf = self._spool_buf_path(p["staged"])
                    meta = self._spool_load(p)
                    data = buf.read_bytes() if buf.exists() else b""
                    buf_start = meta.get("size", 0) - len(data)
                    end = min(offset + size, meta.get("size", 0))
                    if offset >= buf_start and end <= buf_start + len(data) and end > offset:
                        s0 = offset - buf_start
                        return data[s0:s0 + (end - offset)]
                    if offset >= meta.get("size", 0):
                        return b""
                    raise OSError(errno.EINVAL, "File is still streaming to Telegram; reopen after upload completes")
                with open(p["staged"], "rb") as f:
                    f.seek(offset)
                    return f.read(size)
            head = self._files().get(path)
        if not head:
            fail(errno.ENOENT)
        return self.store.read(head, offset, size)  # network I/O outside the lock

    def _touch(self, path):
        self.db.x("UPDATE pending SET gen=gen+1,error=NULL WHERE path=?", path)

    def write(self, path, data, offset):
        with self.lock:
            p = self._pending(path)
        if p and self._is_spool(p):
            # Streaming mode: sequential only, tiny local buffer.
            self._ensure_local_space(min(len(data), 8 * (1 << 20)), "stream buffer")
            with self.lock:
                p = self._pending(path) or self._stage(path)
                meta = self._spool_load(p)
                if offset != meta.get("size", 0):
                    raise OSError(errno.EINVAL, "Streaming upload supports sequential writes only")
                self._spool_append(p, data)
                self._touch(path)
                return len(data)
        self._ensure_local_space(len(data), "write")
        self._hydrate(path)
        with self.lock:
            p = self._stage(path)
            with open(p["staged"], "r+b") as f:
                f.seek(offset)
                f.write(data)
            self._touch(path)
            return len(data)

    def truncate(self, path, length):
        with self.lock:
            p = self._pending(path)
        if p and self._is_spool(p):
            meta = self._spool_load(p)
            if length == meta.get("size", 0) or (length == 0 and meta.get("size", 0) == 0):
                return
            raise OSError(errno.EINVAL, "Streaming upload does not support random truncate")
        if length:
            self._hydrate(path)
        with self.lock:
            p = self._stage(path, keep_content=length > 0)
            os.truncate(p["staged"], length)
            self._touch(path)
        self.wake.set()

    def fsync(self, path):
        with self.lock:
            p = self._pending(path)
            if p:
                if self._is_spool(p):
                    # Ensure buffered bytes are durable in local buffer; final upload happens on close.
                    buf = self._spool_buf_path(p["staged"])
                    if buf.exists():
                        with open(buf, "rb+") as f:
                            os.fsync(f.fileno())
                    return
                with open(p["staged"], "rb+") as f:
                    os.fsync(f.fileno())

    def unlink(self, path):
        """Hides the file. Remote chunks are never deleted."""
        with self.lock:
            p, head = self._pending(path), self._files().get(path)
            if not p and not head:
                fail(errno.ENOENT)
            if head:
                self.store.publish(path, [head["rev"]], deleted=True)
            if p:
                self._ns("DELETE FROM pending WHERE path=?", path)
                Path(p["staged"]).unlink(missing_ok=True)
        self.wake.set()

    def _move(self, old, new):
        p, head, target = self._pending(old), self._files().get(old), self._files().get(new)
        replaced = self._pending(new)
        if replaced:
            self._ns("DELETE FROM pending WHERE path=?", new)
            Path(replaced["staged"]).unlink(missing_ok=True)
        if head:
            body = {k: v for k, v in head.items() if k not in
                    ("tdrive", "v", "rev", "path", "parents", "created_ns", "deleted", "legacy")}
            moved = self.store.publish(new, [target["rev"] if target else None], **body)
            self.store.publish(old, [head["rev"]], deleted=True)
            target = moved
        elif target:
            self.store.publish(new, [target["rev"]], deleted=True)
        if p:
            self._ns("UPDATE pending SET path=?,parent=?,gen=gen+1 WHERE path=?",
                      new, target["rev"] if target else None, old)

    def rename(self, old, new):
        with self.lock:
            if old == new:
                return
            self._parent_exists(new)
            if old in self._all_files():
                if new in self._dirs():
                    fail(errno.EISDIR)
                self._move(old, new)
            elif old in self._dirs() and old:
                if new in self._all_files() or new in self._dirs() or new.startswith(old + "/"):
                    fail(errno.EEXIST if not new.startswith(old + "/") else errno.EINVAL)
                files = [p for p in self._all_files() if p.startswith(old + "/")]
                dirs = [d for d in self._dirs() if d == old or d.startswith(old + "/")]
                for path in files:
                    self._move(path, new + path[len(old):])
                for d in dirs:
                    self._ns("DELETE FROM dirs WHERE path=?", d)
                    self._ns("INSERT OR IGNORE INTO dirs VALUES (?)", new + d[len(old):])
            else:
                fail(errno.ENOENT)
        self.wake.set()

    # ---- background uploader ---------------------------------------------
    def flush_once(self) -> int:
        """Upload closed, dirty files. Spools stream chunks with tiny local buffer."""
        done = 0
        if self.db.flag("paused") == "1":
            return 0
        rows = self.db.q("SELECT * FROM pending")
        def _size(r):
            try:
                if str(r["staged"]).endswith(".spool"):
                    return json.loads(Path(r["staged"] + ".json").read_text(encoding="utf-8")).get("size", 0)
                return os.path.getsize(r["staged"])
            except Exception:
                return 0
        rows.sort(key=_size)
        for row in rows:
            path = row["path"]
            if self.open_count.get(path) or not os.path.exists(row["staged"]):
                continue
            snapshot = self.staging / f"snap-{uuid.uuid4().hex}"
            try:
                with self.lock:
                    current = self._pending(path)
                    if not current:
                        continue
                    if self._is_spool(current):
                        manifest = self._spool_finalize(current)
                        latest = self._pending(path)
                        unchanged = latest and latest["gen"] == current["gen"] and latest["staged"] == current["staged"]
                        if unchanged and not self.open_count.get(path):
                            self._ns("DELETE FROM pending WHERE path=?", path)
                            done += 1
                        elif latest:
                            self.db.x("UPDATE pending SET parent=? WHERE path=?", manifest["rev"], path)
                        else:
                            self.store.publish(path, [manifest["rev"]], deleted=True)
                        continue
                    shutil.copyfile(current["staged"], snapshot)
                manifest = self.store.upload(snapshot, path, current["parent"])
                with self.lock:
                    latest = self._pending(path)
                    unchanged = latest and latest["gen"] == current["gen"] and latest["staged"] == current["staged"]
                    if unchanged and not self.open_count.get(path):
                        self._ns("DELETE FROM pending WHERE path=?", path)
                        Path(current["staged"]).unlink(missing_ok=True)
                        done += 1
                    elif latest:
                        self.db.x("UPDATE pending SET parent=? WHERE path=?", manifest["rev"], path)
                    else:
                        self.store.publish(path, [manifest["rev"]], deleted=True)
            except Paused:
                break
            except Exception as exc:
                log.error("Upload of %s failed: %s", path, exc)
                self.db.x("UPDATE pending SET error=? WHERE path=?", str(exc), path)
                self.db.record_transfer(path, "upload", "failed", str(exc))
            finally:
                snapshot.unlink(missing_ok=True)
        try:
            self.store.flush_manifests()
        except Exception as exc:
            log.warning("Offline; manifests queued: %s", exc)
        return done

    def start(self, interval=60):
        for stale in self.staging.glob("snap-*"):
            stale.unlink(missing_ok=True)
        def loop():
            last, observed = 0.0, 0.0
            obs_interval = (self.observer.cfg.observer_interval_s if self.observer and self.observer.cfg else 2)
            while not self.stop_event.is_set():
                try:
                    if self.observer and time.monotonic() - observed >= obs_interval:
                        observed = time.monotonic()
                        self.observer.step()
                    if time.monotonic() - last >= interval:
                        last = time.monotonic()
                        self.store.refresh()
                    self.flush_once()
                except Exception as exc:
                    log.warning("Background cycle failed: %s", exc)
                self.wake.wait(min(5, max(0.5, obs_interval))); self.wake.clear()
        self.thread = threading.Thread(target=loop, daemon=True, name="TDriveUploader")
        self.thread.start()

    def stop(self):
        self.stop_event.set(); self.wake.set()
        if self.thread:
            self.thread.join(timeout=30)
        self.store.close()
