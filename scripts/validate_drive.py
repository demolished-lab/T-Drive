"""Mount a throwaway drive backed by a temp folder (no Telegram) and exercise it.
Windows: python scripts\\validate_drive.py X:     Linux: python scripts/validate_drive.py /tmp/mnt"""
import hashlib, os, shutil, subprocess, sys, tempfile, time, traceback
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def serve(base, mountpoint):
    from tdrive.backends.local import LocalBackend
    from tdrive.cache import ChunkCache
    from tdrive.db import Database
    from tdrive.store import Store
    from tdrive.vfs import VirtualFS
    from tdrive.winfsp_mount import mount_with_winfsp
    b = Path(base)
    store = Store(LocalBackend(b / "remote"), Database(b / "db"), ChunkCache(b / "cache", 1 << 30, 0), b"v" * 32)
    mount_with_winfsp(VirtualFS(store, b / "staging"), mountpoint)

def main(mountpoint):
    base = Path(tempfile.mkdtemp(prefix="tdrive-validate-"))
    root = Path(mountpoint + os.sep if mountpoint.endswith(":") else mountpoint)
    if os.name != "nt":
        root.mkdir(parents=True, exist_ok=True)
    elif root.exists():
        sys.exit(f"{mountpoint} is already in use; pick a free letter")
    proc = subprocess.Popen([sys.executable, __file__, "--serve", str(base), mountpoint])
    data, failures = os.urandom(20 * 1024 * 1024), []

    def uploaded():
        for _ in range(150):
            staging = base / "staging"
            if staging.exists() and not any(staging.iterdir()):
                return True
            time.sleep(0.2)
        return False

    def check(name, fn):
        try:
            assert fn(), "unexpected result"
            print("PASS", name)
        except Exception:
            failures.append(name); print("FAIL", name); traceback.print_exc()

    def seek():
        with open(root / "docs" / "big.bin", "rb") as f:
            f.seek(15_000_000)
            return f.read(4096) == data[15_000_000:15_004_096]

    def safe_save():
        (root / "note.txt").write_text("v1"); uploaded()
        (root / "note.tmp").write_text("v2")
        os.replace(root / "note.tmp", root / "note.txt")
        return uploaded() and (root / "note.txt").read_text() == "v2"

    try:
        for _ in range(100):
            if (root.exists() if os.name == "nt" else os.path.ismount(root)) or proc.poll() is not None:
                break
            time.sleep(0.2)
        mounted = proc.poll() is None and (root.exists() if os.name == "nt" else os.path.ismount(root))
        check("mount", lambda: mounted)
        if mounted:
            check("create folder", lambda: (root / "docs").mkdir() or (root / "docs").is_dir())
            check("write 20 MB", lambda: (root / "docs" / "big.bin").write_bytes(data) == len(data))
            check("background upload", uploaded)
            shutil.rmtree(base / "cache" , ignore_errors=True); (base / "cache").mkdir(exist_ok=True)
            check("seek and read", seek)
            check("full read hash", lambda: hashlib.sha256((root / "docs" / "big.bin").read_bytes()).digest()
                  == hashlib.sha256(data).digest())
            check("overwrite on save (temp + replace)", safe_save)
            check("non-ASCII name", lambda: (root / "नोट é.txt").write_text("ok") == 2 and "नोट é.txt" in os.listdir(root))
            check("rename folder", lambda: os.rename(root / "docs", root / "moved") or (root / "moved" / "big.bin").exists())
            check("delete", lambda: os.remove(root / "moved" / "big.bin") or not (root / "moved" / "big.bin").exists())
    finally:
        if os.name != "nt":
            subprocess.run(["fusermount", "-u", str(root)], capture_output=True)
        proc.terminate(); proc.wait(20)
    print(f"\n{len(failures)} failure(s). Temporary data: {base}")
    return 1 if failures or not mounted else 0

if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(*sys.argv[2:4])
    else:
        sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "X:"))
