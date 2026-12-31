"""Chunked, resumable, verified storage with append-only revision manifests."""
from __future__ import annotations
import errno, hashlib, json, logging, threading, time, uuid
from collections import deque
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from cryptography.exceptions import InvalidTag
from . import planner
from .cache import ChunkCache, file_sha256
from .crypto import key_id, seal, unseal
from .retry import PermanentError, with_retry

log = logging.getLogger("tdrive.store")
MiB = 1 << 20
MANIFEST_MAGIC = b"TDM3E"


class Paused(Exception):
    def __init__(self, reason: str = ""):
        super().__init__(reason or "paused")
        self.reason = reason or "paused"


class SourceChanged(Exception):
    pass


class Store:
    def __init__(self, backend, db, cache: ChunkCache, key: bytes | None = None,
                 chunk_size: int = 0, workers: int = 2, readahead: int = 2,
                 max_blob_size: int | None = None, governor=None, stop=None):
        self.backend, self.db, self.cache, self.key = backend, db, cache, key
        self.chunk_size, self.readahead = chunk_size, readahead
        self.max_blob_size = max_blob_size or getattr(backend, "max_blob_size", 1900 * MiB)
        self.governor, self.stop = governor, stop
        self.pool = ThreadPoolExecutor(max_workers=max(1, workers))
        self.plain: OrderedDict[str, bytes] = OrderedDict()  # few decrypted chunks in RAM
        self.lock = threading.Lock()
        self.last_index: dict[str, int] = {}
        self.version = 0  # bumped on every namespace change
        self.tier = "unknown"

    def _retry(self, fn):
        return with_retry(fn, governor=self.governor, stop=self.stop)

    def _local_free(self) -> int:
        import shutil
        try:
            return shutil.disk_usage(self.cache.root).free
        except OSError:
            return 0

    def preflight(self, needed_bytes: int = 0, purpose: str = "operation"):
        """Refuse work that would violate real local headroom/quota limits."""
        import shutil
        free = self._local_free()
        hard_floor = int(self.db.flag("min_free_mb") or 0) * MiB
        # fall back to common floor when config is not in DB
        if hard_floor <= 0:
            hard_floor = 2 * (1 << 30)
        needed = needed_bytes + hard_floor
        if free < needed:
            raise OSError(errno.ENOSPC,
                          f"Not enough local free space for {purpose}: need {needed_bytes // MiB} MB + headroom, "
                          f"only {free // MiB} MB free")
        if self.db.flag("paused") == "1":
            reason = self.db.flag("pause_reason") or "paused"
            raise Paused(reason)

    def _remember_blob(self, blob_sha: str, remote_id: str, size: int):
        self.db.x("INSERT OR IGNORE INTO blobs VALUES (?,?,?,?)",
                  blob_sha, remote_id, size, time.time_ns())

    def _known_blob(self, blob_sha: str) -> str | None:
        rows = self.db.q("SELECT remote_id FROM blobs WHERE sha256=?", blob_sha)
        return rows[0]["remote_id"] if rows else None

    # ---- catalogue -------------------------------------------------------
    def _save(self, m: dict, remote_id=None):
        self.db.x("INSERT OR IGNORE INTO revisions VALUES (?,?,?,?,?,?)",
                  m["rev"], self.backend.name, m["path"], m["created_ns"], json.dumps(m), remote_id)
        self.version += 1

    def current(self) -> dict[str, dict]:
        """path -> manifest. Divergent heads (two writers) surface as conflict copies."""
        rows = self.db.q("SELECT manifest FROM revisions WHERE backend=? ORDER BY created_ns,rev", self.backend.name)
        revs = [json.loads(r["manifest"]) for r in rows]
        replaced = {p for m in revs for p in m.get("parents", [])}
        heads: dict[str, list] = {}
        for m in revs:
            if m["rev"] not in replaced:
                heads.setdefault(m["path"], []).append(m)
        out = {}
        for path, items in heads.items():
            newest = items[-1]
            if not newest.get("deleted"):
                out[path] = newest
            for other in items[:-1]:
                # v0.2 objects had no lineage: older ones are history, not conflicts.
                if other.get("deleted") or other.get("legacy") or other.get("sha256") == newest.get("sha256"):
                    continue
                p = PurePosixPath(path)
                out[str(p.with_name(f"{p.stem}.conflict-{other['rev'][:8]}{p.suffix}"))] = other
        return out

    def history(self, path: str) -> list[dict]:
        """All non-deleted revisions for `path`, newest last."""
        return [json.loads(r["manifest"]) for r in self.db.q(
            "SELECT manifest FROM revisions WHERE backend=? AND path=? ORDER BY created_ns,rev",
            self.backend.name, path) if not json.loads(r["manifest"]).get("deleted")]

    def publish(self, path, parents=(), deleted=False, **fields) -> dict:
        """Commit locally (works offline); flush_manifests() sends it to the backend."""
        m = {"tdrive": "manifest", "v": 3, "rev": uuid.uuid4().hex, "path": path,
             "parents": [p for p in parents if p], "created_ns": time.time_ns(), "deleted": deleted, **fields}
        self._save(m)
        return m

    def flush_manifests(self) -> int:
        sent = 0
        for row in self.db.q("SELECT rev,manifest FROM revisions WHERE backend=? AND remote_id IS NULL "
                             "ORDER BY created_ns", self.backend.name):
            data = row["manifest"].encode()
            if self.key:  # hides file names from the provider
                data = MANIFEST_MAGIC + seal(data, self.key, MANIFEST_MAGIC)
            blob_sha = hashlib.sha256(data).hexdigest()
            rid = self._known_blob(blob_sha)
            if rid is None:
                rid = self._retry(lambda: self.backend.put_manifest(f"{row['rev']}.tdm", data))
                self._remember_blob(blob_sha, rid, len(data))
            self.db.x("UPDATE revisions SET remote_id=? WHERE rev=?", rid, row["rev"])
            sent += 1
        return sent

    def refresh(self) -> int:
        """Import remote manifests. Returns how many could not be decrypted."""
        known = {r["remote_id"] for r in self.db.q(
            "SELECT remote_id FROM revisions WHERE backend=? AND remote_id IS NOT NULL", self.backend.name)}
        unreadable = 0
        for rid, data in self.backend.iter_manifests(known):
            try:
                if data.startswith(MANIFEST_MAGIC):
                    if not self.key:
                        raise InvalidTag()
                    data = unseal(data[len(MANIFEST_MAGIC):], self.key, MANIFEST_MAGIC)
                m = json.loads(data)
                self._save(m, rid)
                if rid:
                    self._remember_blob(hashlib.sha256(data).hexdigest(), rid, len(data))
            except (InvalidTag, ValueError, KeyError) as exc:
                unreadable += 1
                log.error("Manifest %s unreadable (wrong key or corrupt): %r", rid, exc)
        for m, rid in self.backend.legacy_manifests(known):
            self._save(m, rid)
        return unreadable

    # ---- streaming upload (small local spool, unlimited remote size) ---------
    def stream_prepare(self, path: str, size_hint: int = 0):
        self.tier = planner.detect_tier(self.backend, self.db)
        local_free = self._local_free()
        plan = planner.plan_chunks(max(size_hint, 1), self.tier, local_free, self.chunk_size)
        chunk_size = min(plan["chunk_size"], self.max_blob_size)
        file_id = uuid.uuid4().hex
        return {"file_id": file_id, "chunk_size": chunk_size, "tier": self.tier}

    def upload_stream_block(self, state: dict, index: int, block: bytes, path: str = "") -> dict:
        if self.db.flag("paused") == "1":
            raise Paused(self.db.flag("pause_reason") or "paused")
        file_id = state["file_id"]
        plain_sha = hashlib.sha256(block).hexdigest()
        done = {r["idx"]: json.loads(r["chunk"]) for r in
                self.db.q("SELECT idx,chunk FROM journal WHERE upload_key=?", file_id)}
        entry = done.get(index)
        if entry and entry.get("plain_sha256") == plain_sha:
            return entry
        blob = seal(block, self.key, f"{file_id}|{index}".encode()) if self.key else block
        blob_sha = hashlib.sha256(blob).hexdigest()
        blob_id = self._known_blob(blob_sha)
        if blob_id is None:
            name = f"{file_id}.{index:06d}.part"
            blob_id = self._retry(lambda: self.backend.put_blob(name, blob))
            self._remember_blob(blob_sha, blob_id, len(blob))
        entry = {"id": blob_id, "size": len(block), "plain_sha256": plain_sha, "sha256": blob_sha}
        self.db.x("INSERT OR REPLACE INTO journal VALUES (?,?,?)", file_id, index, json.dumps(entry))
        return entry

    def finalize_stream(self, state: dict, path: str, parent: str | None, chunks: list[dict], size: int, digest: str) -> dict:
        kid = key_id(self.key) if self.key else None
        chunk_size = state["chunk_size"]
        file_id = state["file_id"]
        m = self.publish(path, [parent], size=size, sha256=digest, chunk_size=chunk_size,
                         chunks=chunks, key_id=kid, file_id=file_id, split_parts=len(chunks))
        self.flush_manifests()
        self.db.x("DELETE FROM journal WHERE upload_key=?", file_id)
        self.db.record_transfer(path, "upload", "success")
        return m

    # ---- upload ----------------------------------------------------------
    def _progress(self, path, direction, done, total):
        now = time.time()
        self.db.x("INSERT INTO progress VALUES (?,?,?,?,?,?) ON CONFLICT(path,direction) DO UPDATE SET "
                  "done=excluded.done,total=excluded.total,updated=excluded.updated,"
                  "started=CASE WHEN excluded.done<progress.done THEN excluded.started ELSE progress.started END",
                  path, direction, done, total, now, now)

    def upload(self, source, path: str, parent: str | None = None) -> dict:
        """Upload with bounded parallel chunk workers and resumable per-chunk journals."""
        source = Path(source)
        size, digest = source.stat().st_size, file_sha256(source)
        self.preflight(min(size, 32 * MiB), purpose=f"upload {path}")
        kid = key_id(self.key) if self.key else None
        for row in self.db.q("SELECT manifest FROM revisions WHERE backend=?", self.backend.name):
            old = json.loads(row["manifest"])
            if not old.get("deleted") and not old.get("legacy") and old.get("sha256") == digest and old.get("key_id") == kid:
                body = {k: old[k] for k in ("size", "sha256", "chunk_size", "chunks", "key_id", "file_id")}
                m = self.publish(path, [parent], **body)
                self.flush_manifests()
                return m

        self.tier = planner.detect_tier(self.backend, self.db)
        plan = planner.plan_chunks(size, self.tier, self._local_free(), self.chunk_size)
        chunk_size = min(plan["chunk_size"], self.max_blob_size)
        file_id = hashlib.sha256(f"{self.backend.name}|{digest}|{chunk_size}|{kid}".encode()).hexdigest()[:32]
        done = {r["idx"]: json.loads(r["chunk"]) for r in
                self.db.q("SELECT idx,chunk FROM journal WHERE upload_key=?", file_id)}
        workers = max(1, getattr(self.pool, "_max_workers", 2))
        window = max(workers, workers * 2)

        def store_chunk(index, block):
            plain_sha = hashlib.sha256(block).hexdigest()
            entry = done.get(index)
            if entry and entry.get("plain_sha256") == plain_sha:
                return entry
            blob = seal(block, self.key, f"{file_id}|{index}".encode()) if self.key else block
            blob_sha = hashlib.sha256(blob).hexdigest()
            blob_id = self._known_blob(blob_sha)
            if blob_id is None:
                name = f"{file_id}.{index:06d}.part"
                blob_id = self._retry(lambda: self.backend.put_blob(name, blob))
                self._remember_blob(blob_sha, blob_id, len(blob))
            entry = {"id": blob_id, "size": len(block), "plain_sha256": plain_sha, "sha256": blob_sha}
            self.db.x("INSERT OR REPLACE INTO journal VALUES (?,?,?)", file_id, index, json.dumps(entry))
            return entry

        pending = deque()
        chunks, whole, sent, index = [], hashlib.sha256(), 0, 0
        failure = None
        with source.open("rb") as f:
            while True:
                if self.db.flag("paused") == "1":
                    failure = Paused()
                    break
                block = f.read(chunk_size)
                if not block:
                    break
                whole.update(block)
                pending.append(self.pool.submit(store_chunk, index, block))
                index += 1
                sent += len(block)
                self._progress(path, "upload", sent, size)
                if len(pending) >= window:
                    try:
                        chunks.append(pending.popleft().result())
                    except Exception as exc:
                        failure = exc
                        break
            # Drain every in-flight task before returning an error. This ensures
            # successful chunks have written their resume journal before retry.
            while pending:
                try:
                    chunks.append(pending.popleft().result())
                except Exception as exc:
                    if failure is None:
                        failure = exc
        if failure is not None:
            raise failure
        if whole.hexdigest() != digest or sent != size:
            raise SourceChanged(f"{path} changed during upload")
        m = self.publish(path, [parent], size=size, sha256=digest, chunk_size=chunk_size,
                         chunks=chunks, key_id=kid, file_id=file_id, split_parts=len(chunks))
        self.flush_manifests()
        self.db.x("DELETE FROM journal WHERE upload_key=?", file_id)
        self.db.record_transfer(path, "upload", "success")
        return m

    # ---- download / ranged read ------------------------------------------
    def _chunk_file(self, entry) -> Path:
        key = f"{self.backend.name}:{entry['id']}"
        def download(tmp):
            return self._retry(lambda: self.backend.get_blob(entry["id"], tmp))
        try:
            return self.cache.fetch(key, entry.get("sha256"), download)
        except PermanentError:
            # Corrupt cached copy or transient missing message: drop cache and retry once.
            self.cache.path(key).unlink(missing_ok=True)
            return self.cache.fetch(key, entry.get("sha256"), download)

    def _read_chunk(self, m, index, start, length) -> bytes:
        try:
            return self._load_chunk(m, index, start, length)
        except FileNotFoundError:  # evicted by another thread between fetch and open
            return self._load_chunk(m, index, start, length)

    def _load_chunk(self, m, index, start, length) -> bytes:
        entry = m["chunks"][index]
        if not m.get("key_id"):  # seek, so large v0.2 parts are never loaded into RAM
            with open(self._chunk_file(entry), "rb") as f:
                f.seek(start)
                return f.read(length)
        if not self.key or key_id(self.key) != m["key_id"]:
            raise PermanentError("The key that encrypted this file is not loaded")
        cache_key = f"{m['file_id']}:{index}:{entry['id']}"
        with self.lock:
            data = self.plain.get(cache_key)
        if data is None:
            blob = self._chunk_file(entry).read_bytes()
            try:
                data = unseal(blob, self.key, f"{m['file_id']}|{index}".encode())
            except InvalidTag as exc:
                raise PermanentError("Chunk failed authentication") from exc
            expected_plain = entry.get("plain_sha256")
            if expected_plain and hashlib.sha256(data).hexdigest() != expected_plain:
                raise PermanentError("Decrypted chunk failed plaintext integrity verification")
            with self.lock:
                self.plain[cache_key] = data
                while len(self.plain) > 3:
                    self.plain.popitem(last=False)
        return data[start:start + length]

    def read(self, m: dict, offset: int, size: int) -> bytes:
        """Byte-range read that fetches only the chunks it touches."""
        end = min(offset + size, m["size"])
        out, base = [], 0
        for index, entry in enumerate(m["chunks"]):
            top = base + entry["size"]
            if top > offset and base < end:
                start = max(0, offset - base)
                out.append(self._read_chunk(m, index, start, min(end, top) - base - start))
                previous = self.last_index.get(m["rev"])
                self.last_index[m["rev"]] = index
                if previous is not None and index == previous + 1:  # sequential: read ahead
                    for ahead in m["chunks"][index + 1:index + 1 + self.readahead]:
                        self.pool.submit(self._chunk_file, ahead)
            base = top
            if base >= end:
                break
        return b"".join(out)

    def materialize(self, m: dict, destination) -> Path:
        """Parallel, bounded whole-file download with ordered writes and final SHA-256."""
        destination = Path(destination)
        self.preflight(m["size"], purpose=f"download {m.get('path','file')}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(destination.name + ".tdrive-download")
        digest, offset = hashlib.sha256(), 0
        workers = max(1, getattr(self.pool, "_max_workers", 2))
        window = max(workers, workers * 2)
        pending = deque()

        def fetch(index, entry):
            return self._read_chunk(m, index, 0, entry["size"])

        with temp.open("wb") as out:
            for index, entry in enumerate(m["chunks"]):
                pending.append(self.pool.submit(fetch, index, entry))
                if len(pending) >= window:
                    block = pending.popleft().result()
                    out.write(block); digest.update(block); offset += len(block)
                    self._progress(m["path"], "download", offset, m["size"])
            while pending:
                block = pending.popleft().result()
                out.write(block); digest.update(block); offset += len(block)
                self._progress(m["path"], "download", offset, m["size"])
        if offset != m["size"] or digest.hexdigest() != m["sha256"]:
            temp.unlink(missing_ok=True)
            self.db.record_transfer(m["path"], "download", "failed", "SHA-256 mismatch")
            raise ValueError(f"Integrity check failed for {m['path']}")
        temp.replace(destination)
        self.db.record_transfer(m["path"], "download", "success")
        return destination

    # ---- integrity audit & self-repair ------------------------------------
    def _event(self, path, detail):
        self.db.x("INSERT INTO integrity_events(path,detail,created_ns) VALUES (?,?,?)",
                  path, detail, time.time_ns())
        log.warning("Integrity: %s — %s", path, detail)

    def _intact(self, m) -> bool:
        """Verify every chunk of a manifest exists and matches its SHA-256."""
        if not m.get("chunks"):
            return True
        for entry in m["chunks"]:
            try:
                self._chunk_file(entry)
            except Exception as exc:
                self._event(m["path"], f"chunk {entry['id']} failed verification: {exc}")
                return False
        return True

    def audit(self, path: str | None = None, repair: bool = True) -> dict:
        """Audit current files; roll back to an intact earlier revision when possible."""
        files = self.current()
        if path:
            if path not in files:
                return {"checked": 0, "repaired": 0, "broken": 1}
            files = {path: files[path]}
        checked, repaired, broken = 0, 0, 0
        for name, head in files.items():
            checked += 1
            if self._intact(head):
                continue
            fixed = False
            if repair:
                for older in reversed(self.history(name)[:-1]):
                    if older["rev"] != head["rev"] and self._intact(older):
                        body = {k: v for k, v in older.items() if k not in
                                ("tdrive", "v", "rev", "path", "parents", "created_ns", "deleted", "legacy")}
                        self.publish(name, [head["rev"]], **body)
                        self.flush_manifests()
                        self._event(name, f"repaired from revision {older['rev'][:8]}")
                        repaired += 1
                        fixed = True
                        break
            if not fixed:
                broken += 1
        return {"checked": checked, "repaired": repaired, "broken": broken}

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)
