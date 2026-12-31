"""On-disk LRU cache of stored blobs. Holds only copies of data already on the backend,
so eviction can never destroy the last copy."""
from __future__ import annotations
import hashlib, os, shutil, threading, uuid
from pathlib import Path

def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()

class ChunkCache:
    def __init__(self, root, max_bytes=4 << 30, min_free=2 << 30):
        self.root = Path(root); self.root.mkdir(parents=True, exist_ok=True)
        self.max_bytes, self.min_free = max_bytes, min_free
        self.lock = threading.Lock()
        self.inflight: dict[str, threading.Lock] = {}
        for stale in self.root.glob("*.tmp"):  # left by a crash
            stale.unlink(missing_ok=True)

    def path(self, key: str) -> Path:
        return self.root / hashlib.sha256(key.encode()).hexdigest()

    def fetch(self, key, sha256, download) -> bytes | Path:
        """Return a verified cached file, calling download(tmp_path) on a miss."""
        target = self.path(key)
        with self.lock:
            guard = self.inflight.setdefault(key, threading.Lock())
        with guard:  # concurrent readers share one download
            if target.exists():
                if not sha256 or file_sha256(target) == sha256:
                    os.utime(target)
                    return target
                target.unlink()
            tmp = self.root / f"{uuid.uuid4().hex}.tmp"
            try:
                download(tmp)
                if sha256 and file_sha256(tmp) != sha256:
                    raise IOError("Downloaded chunk failed SHA-256 verification")
                os.replace(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)
        self.evict(keep=target)
        return target

    def pin(self, key, pinned=True):
        marker = Path(f"{self.path(key)}.pin")
        marker.touch() if pinned else marker.unlink(missing_ok=True)

    def _entries(self):
        out = []
        for p in self.root.iterdir():
            if not p.suffix:
                try:
                    out.append((p.stat().st_mtime, p.stat().st_size, p))
                except FileNotFoundError:
                    pass
        return sorted(out)

    def usage(self) -> int:
        return sum(e[1] for e in self._entries())

    def evict(self, keep=None, everything=False):
        with self.lock:
            entries = self._entries(); used = sum(e[1] for e in entries)
            for _, size, p in entries:
                if not everything and used <= self.max_bytes and shutil.disk_usage(self.root).free >= self.min_free:
                    break
                if p != keep and not Path(f"{p}.pin").exists():
                    try:
                        p.unlink(missing_ok=True); used -= size
                    except PermissionError:  # open on Windows
                        pass
