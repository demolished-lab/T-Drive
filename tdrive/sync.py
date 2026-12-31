"""Workspace sync (the `subst` fallback mode), built on Store."""
from __future__ import annotations
import time
from pathlib import Path
from .cache import ChunkCache, file_sha256 as sha256_file
from .models import RemoteObject
from .store import Store

class SyncEngine:
    """Uploads changes, downloads remote-only files, keeps both copies on conflict,
    never deletes."""
    def __init__(self, workspace, backend, db, encrypt: bool = False, key: bytes | None = None, store=None):
        if encrypt and not key:
            raise ValueError("Encryption enabled but no key supplied")
        self.workspace, self.backend, self.db = Path(workspace), backend, db
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.store = store or Store(backend, db, ChunkCache(db.path.parent / "sync-cache"), key if encrypt else None)

    def _record(self, rel, path, m):
        st = path.stat()
        self.db.set_file(rel, st.st_size, st.st_mtime_ns, m["sha256"], self.backend.name, m["rev"], {})

    def upload_file(self, path) -> RemoteObject:
        path = Path(path)
        rel = path.relative_to(self.workspace).as_posix()
        head = self.store.current().get(rel)
        if not head or head["sha256"] != sha256_file(path):
            head = self.store.upload(path, rel, head["rev"] if head else None)
        self._record(rel, path, head)
        return RemoteObject(head["rev"], rel, head["size"], head["sha256"], head)

    def download(self, obj: RemoteObject, relative_path: str) -> Path:
        destination = (self.workspace / relative_path).resolve()
        if not destination.is_relative_to(self.workspace.resolve()):
            raise ValueError(f"Unsafe remote path: {relative_path}")
        m = obj.metadata if "chunks" in obj.metadata else self.store.current()[relative_path]
        self.store.materialize(m, destination)
        self._record(relative_path, destination, m)
        self.db.record_transfer(relative_path, "download", "success")
        return destination

    def _local(self):
        return {p.relative_to(self.workspace).as_posix(): p for p in self.workspace.rglob("*")
                if p.is_file() and ".tdrive" not in p.relative_to(self.workspace).as_posix()}

    def sync_uploads(self):
        return [self.upload_file(p) for p in self._local().values()]

    def sync_bidirectional(self):
        self.store.refresh()
        self.store.flush_manifests()
        remote, local, actions = self.store.current(), self._local(), []
        deleted = {r["path"] for r in self.db.q("SELECT path FROM revisions WHERE backend=?", self.backend.name)} - set(remote)
        for rel in sorted(set(remote) | set(local)):
            path, m, row = local.get(rel), remote.get(rel), self.db.get_file(rel)
            known = row["sha256"] if row else None
            obj = RemoteObject(m["rev"], rel, m["size"], m["sha256"], m) if m else None
            if path is None:
                self.download(obj, rel); actions.append(("download", rel))
                continue
            digest = sha256_file(path)
            if m is None:
                if rel in deleted and digest == known:
                    continue  # deleted elsewhere: keep the local copy, do not resurrect
                self.upload_file(path); actions.append(("upload", rel))
            elif digest == m["sha256"]:
                self._record(rel, path, m)
            elif digest != known and m["sha256"] == known:
                self.upload_file(path); actions.append(("upload", rel))
            elif digest == known:
                self.download(obj, rel); actions.append(("download", rel))
            else:
                copy = path.with_name(f"{path.stem}.local-conflict-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}")
                path.replace(copy)
                self.download(obj, rel)
                actions.append(("conflict-preserved", copy.relative_to(self.workspace).as_posix()))
        return actions
