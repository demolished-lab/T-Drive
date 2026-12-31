from __future__ import annotations
import json, os, shutil, uuid
from pathlib import Path
from .base import StorageBackend
from ..cache import file_sha256
from ..models import RemoteObject
from ..retry import PermanentError

class LocalBackend(StorageBackend):
    """Folder-backed store (second disk, NAS share, tests)."""
    name = "local"

    def __init__(self, root: str | Path):
        self.root = Path(root)
        for sub in ("objects", "blobs", "manifests"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def _write(self, folder, name, data):
        tmp = self.root / folder / f"{name}.tmp"
        with tmp.open("wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, self.root / folder / name)
        return name

    def put_blob(self, name, data):
        return self._write("blobs", f"{uuid.uuid4().hex}.blob", data)

    def get_blob(self, blob_id, destination):
        source = self.root / "blobs" / blob_id
        if not source.exists():
            source = self.root / "objects" / blob_id  # v0.2 layout
        if not source.exists():
            raise PermanentError(f"Chunk {blob_id} is missing from the backend")
        shutil.copyfile(source, destination)

    def put_manifest(self, name, data):
        return self._write("manifests", name, data)

    def iter_manifests(self, known):
        for p in (self.root / "manifests").glob("*.tdm"):
            if p.name not in known:
                yield p.name, p.read_bytes()

    def legacy_manifests(self, known):
        for meta in (self.root / "objects").glob("*.json"):
            oid, blob = meta.stem, self.root / "objects" / meta.stem
            if f"legacy-{oid}" in known or not blob.exists():
                continue
            size = blob.stat().st_size
            yield ({"rev": f"legacy-{oid}", "legacy": True, "parents": [], "deleted": False,
                    "path": json.loads(meta.read_text("utf-8"))["logical_name"],
                    "created_ns": meta.stat().st_mtime_ns, "size": size, "sha256": file_sha256(blob),
                    "chunk_size": size, "chunks": [{"id": oid, "size": size}], "key_id": None,
                    "file_id": oid}, f"legacy-{oid}")

    # v0.2 writer/reader, kept so old data and callers keep working
    def put(self, source: Path, logical_name: str, sha256: str) -> RemoteObject:
        oid = uuid.uuid4().hex
        shutil.copyfile(source, self.root / "objects" / oid)
        meta = {"logical_name": logical_name}
        (self.root / "objects" / f"{oid}.json").write_text(json.dumps(meta), encoding="utf-8")
        return RemoteObject(oid, logical_name, (self.root / "objects" / oid).stat().st_size, sha256, meta)

    def list_objects(self):
        out = [RemoteObject(m["rev"], m["path"], m["size"], m["sha256"], m) for m, _ in self.legacy_manifests(set())]
        for _, data in self.iter_manifests(set()):
            if data.startswith(b"{"):
                m = json.loads(data)
                if not m["deleted"]:
                    out.append(RemoteObject(m["rev"], m["path"], m["size"], m["sha256"], m))
        return out
