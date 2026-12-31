"""FUSE adapter. On Windows mfusepy drives WinFsp's FUSE API; on Linux, libfuse
(used for integration testing)."""
from __future__ import annotations
import errno, logging, os, shutil, stat
import mfusepy as fuse

log = logging.getLogger("tdrive.mount")

class TDriveOperations(fuse.Operations):
    use_ns = False

    def __init__(self, fs, virtual_capacity: int = 1 << 50):
        self.fs = fs
        self.virtual_capacity = int(virtual_capacity)

    def __call__(self, op, *args):
        try:
            return super().__call__(op, *args)
        except OSError as exc:
            raise fuse.FuseOSError(exc.errno or errno.EIO)
        except Exception:
            log.exception("%s failed", op)
            raise fuse.FuseOSError(errno.EIO)

    @staticmethod
    def _p(path):
        return path.strip("/")

    def getattr(self, path, fh=None):
        s = self.fs.stat(self._p(path))
        uid, gid = (os.getuid(), os.getgid()) if hasattr(os, "getuid") else (0, 0)
        return {"st_mode": (stat.S_IFDIR | 0o755) if s["dir"] else (stat.S_IFREG | 0o644),
                "st_nlink": 2 if s["dir"] else 1, "st_size": s["size"], "st_uid": uid, "st_gid": gid,
                "st_mtime": s["mtime"], "st_atime": s["mtime"], "st_ctime": s["mtime"]}

    def readdir(self, path, fh):
        return [".", ".."] + self.fs.listdir(self._p(path))

    def open(self, path, flags):
        self.fs.open(self._p(path)); return 0

    def create(self, path, mode, fi=None):
        self.fs.create(self._p(path)); return 0

    def read(self, path, size, offset, fh):
        return self.fs.read(self._p(path), size, offset)

    def write(self, path, data, offset, fh):
        return self.fs.write(self._p(path), data, offset)

    def truncate(self, path, length, fh=None):
        self.fs.truncate(self._p(path), length); return 0

    def fsync(self, path, datasync, fh):
        self.fs.fsync(self._p(path)); return 0

    def release(self, path, fh):
        self.fs.release(self._p(path)); return 0

    def unlink(self, path):
        self.fs.unlink(self._p(path)); return 0

    def mkdir(self, path, mode):
        self.fs.mkdir(self._p(path)); return 0

    def rmdir(self, path):
        self.fs.rmdir(self._p(path)); return 0

    def rename(self, old, new):
        self.fs.rename(self._p(old), self._p(new)); return 0

    # Windows applications set these routinely; accept them.
    def chmod(self, path, mode):
        return 0

    def chown(self, path, uid, gid):
        return 0

    def utimens(self, path, times=None):
        return 0

    def flush(self, path, fh):
        return 0

    def statfs(self, path):
        # Display the configured virtual cloud capacity (1 PB by default).
        # The observer watchdog enforces real local/quota limits; `status`
        # reports the honest local and remote numbers behind this figure.
        used = 0
        try:
            rows = self.fs.db.q("SELECT COALESCE(SUM(size),0) AS total FROM blobs")
            used = int(rows[0]["total"]) if rows else 0
        except Exception:
            pass
        total = max(4096, self.virtual_capacity)
        free = max(0, total - used)
        return {"f_bsize": 4096, "f_frsize": 4096, "f_blocks": total // 4096,
                "f_bfree": free // 4096, "f_bavail": free // 4096, "f_namemax": 255}

def mount_with_winfsp(fs, mountpoint: str = "T:", interval: int = 60,
                      virtual_capacity_pb: float = 1.0):
    """Blocks until unmounted."""
    options = {"foreground": True, "nothreads": False}
    if os.name == "nt":
        options.update(uid=-1, gid=-1, volname="T-Drive")
    virtual_capacity = int(virtual_capacity_pb * (1 << 50)) or (1 << 50)
    fs.start(interval)
    try:
        fuse.FUSE(TDriveOperations(fs, virtual_capacity), mountpoint, **options)
    finally:
        fs.stop()
