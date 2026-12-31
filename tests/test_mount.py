"""Real kernel mount. Runs only where FUSE is usable (not a substitute for WinFsp testing)."""
import os, subprocess, sys, textwrap, time
import pytest

@pytest.mark.skipif(sys.platform != "linux" or not os.access("/dev/fuse", os.R_OK | os.W_OK), reason="needs Linux FUSE")
def test_real_mount(tmp_path):
    pytest.importorskip("mfusepy")
    mnt = tmp_path / "mnt"; mnt.mkdir()
    script = textwrap.dedent(f"""
        from tdrive.backends.local import LocalBackend
        from tdrive.cache import ChunkCache
        from tdrive.db import Database
        from tdrive.store import Store
        from tdrive.vfs import VirtualFS
        from tdrive.winfsp_mount import mount_with_winfsp
        s = Store(LocalBackend({str(tmp_path / 'r')!r}), Database({str(tmp_path / 'db')!r}),
                  ChunkCache({str(tmp_path / 'c')!r}, 1<<30, 0), b'k'*32, 65536)
        mount_with_winfsp(VirtualFS(s, {str(tmp_path / 's')!r}), {str(mnt)!r})
    """)
    proc = subprocess.Popen([sys.executable, "-c", script], stderr=subprocess.PIPE)
    try:
        for _ in range(50):
            if os.path.ismount(mnt) or proc.poll() is not None:
                break
            time.sleep(0.1)
        if not os.path.ismount(mnt):
            pytest.skip("FUSE mount not permitted here")
        data = os.urandom(3_000_000)
        (mnt / "dir").mkdir()
        (mnt / "dir" / "big.bin").write_bytes(data)
        for _ in range(100):
            if (tmp_path / "s").exists() and not list((tmp_path / "s").iterdir()):
                break
            time.sleep(0.2)
        assert not list((tmp_path / "s").iterdir()), "upload did not complete"
        with open(mnt / "dir" / "big.bin", "rb") as f:
            f.seek(2_000_000); assert f.read(1000) == data[2_000_000:2_001_000]
        os.rename(mnt / "dir" / "big.bin", mnt / "renamed.bin")
        assert (mnt / "renamed.bin").read_bytes() == data
        os.remove(mnt / "renamed.bin"); os.rmdir(mnt / "dir")
        assert os.listdir(mnt) == []
    finally:
        subprocess.run(["fusermount", "-u", str(mnt)], capture_output=True)
        proc.kill(); proc.wait()
