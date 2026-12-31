import hashlib, os
import pytest
from tdrive.backends.local import LocalBackend
from tdrive.cache import ChunkCache
from tdrive.crypto import export_recovery_key, import_recovery_key
from tdrive.db import Database
from tdrive.retry import PermanentError, with_retry
from tdrive.store import Store
from tdrive.vfs import VirtualFS

KEY = b"k" * 32
CHUNK = 1024

class Counting(LocalBackend):
    puts = gets = 0
    fail_after = None
    def put_blob(self, name, data):
        if self.fail_after is not None and self.puts >= self.fail_after:
            raise PermanentError("network down")
        self.puts += 1
        return super().put_blob(name, data)
    def get_blob(self, blob_id, dest):
        self.gets += 1
        super().get_blob(blob_id, dest)

def make(tmp_path, name="a", key=KEY, backend=None, cache_max=1 << 30):
    backend = backend or Counting(tmp_path / "remote")
    cache = ChunkCache(tmp_path / name / "cache", cache_max, 0)
    return Store(backend, Database(tmp_path / name / "db"), cache, key, CHUNK, readahead=0)

def src(tmp_path, data, name="f"):
    p = tmp_path / name; p.write_bytes(data); return p

def test_chunked_encrypted_roundtrip_and_names_hidden(tmp_path):
    s, data = make(tmp_path), os.urandom(CHUNK * 5 + 7)
    m = s.upload(src(tmp_path, data), "secret-name.bin")
    assert len(m["chunks"]) == 6
    assert s.materialize(m, tmp_path / "out").read_bytes() == data
    for p in (tmp_path / "remote").rglob("*"):
        if p.is_file():
            raw = p.read_bytes()
            assert b"secret-name" not in raw and data[:64] not in raw

def test_range_read_fetches_only_needed_chunks(tmp_path):
    s, data = make(tmp_path), os.urandom(CHUNK * 20)
    m = s.upload(src(tmp_path, data), "v.mp4")
    assert s.read(m, CHUNK * 7 + 10, CHUNK) == data[CHUNK * 7 + 10:CHUNK * 8 + 10]
    assert s.backend.gets == 2

def test_upload_resumes_without_resending(tmp_path):
    s, data = make(tmp_path), os.urandom(CHUNK * 6)
    s.backend.fail_after = 4
    with pytest.raises(PermanentError):
        s.upload(src(tmp_path, data), "r")
    s.backend.fail_after = None
    m = s.upload(src(tmp_path, data), "r")
    assert s.backend.puts == 6 and s.materialize(m, tmp_path / "o").read_bytes() == data

def test_interrupted_download_resumes(tmp_path):
    s, data = make(tmp_path), os.urandom(CHUNK * 4)
    m = s.upload(src(tmp_path, data), "d")
    s.read(m, 0, CHUNK * 2)
    s.backend.gets = 0
    s.materialize(m, tmp_path / "o")
    assert s.backend.gets == 2

@pytest.mark.parametrize("damage", ["corrupt", "missing"])
def test_bad_chunks_are_rejected(tmp_path, damage):
    s = make(tmp_path)
    m = s.upload(src(tmp_path, os.urandom(CHUNK * 2)), "c")
    blob = tmp_path / "remote" / "blobs" / m["chunks"][1]["id"]
    blob.write_bytes(b"junk") if damage == "corrupt" else blob.unlink()
    with pytest.raises(Exception):
        s.materialize(m, tmp_path / "o")
    assert not (tmp_path / "o").exists()

def test_duplicates_share_chunks(tmp_path):
    s = make(tmp_path); data = os.urandom(CHUNK * 3)
    s.upload(src(tmp_path, data), "a"); s.upload(src(tmp_path, data), "b")
    assert s.backend.puts == 3 and set(s.current()) == {"a", "b"}

def test_second_device_rebuilds_and_concurrent_edits_keep_both(tmp_path):
    a, b = make(tmp_path, "a"), make(tmp_path, "b")
    base = a.upload(src(tmp_path, b"base"), "n.txt")
    assert b.refresh() == 0 and "n.txt" in b.current()
    a.upload(src(tmp_path, b"from-a"), "n.txt", base["rev"])
    b.upload(src(tmp_path, b"from-b"), "n.txt", base["rev"])
    a.refresh()
    names = sorted(a.current())
    assert len(names) == 2 and names[0].startswith("n.conflict-")

def test_wrong_key_is_reported(tmp_path):
    make(tmp_path).upload(src(tmp_path, b"x"), "x")
    other = make(tmp_path, "b", key=b"z" * 32)
    assert other.refresh() == 1 and other.current() == {}

def test_cache_eviction_respects_limit_and_pins(tmp_path):
    s = make(tmp_path, cache_max=CHUNK * 3)
    m = s.upload(src(tmp_path, os.urandom(CHUNK * 8)), "e")
    pinned = f"local:{m['chunks'][0]['id']}"
    s.read(m, 0, 1); s.cache.pin(pinned)
    s.materialize(m, tmp_path / "o")
    assert s.cache.path(pinned).exists() and s.cache.usage() <= CHUNK * 4

def test_retry_and_floodwait():
    class FloodWaitError(Exception):
        seconds = 7
    errors, waits = [FloodWaitError(), ConnectionError()], []
    def fn():
        if errors:
            raise errors.pop(0)
        return "ok"
    assert with_retry(fn, sleep=waits.append) == "ok" and waits[0] == 8 and len(waits) == 2

def test_vfs_write_restart_rename_delete(tmp_path):
    s = make(tmp_path); fs = VirtualFS(s, tmp_path / "staging")
    fs.mkdir("d"); fs.create("d/f"); fs.write("d/f", b"hello world", 0)
    assert fs.flush_once() == 0            # still open
    fs.release("d/f")
    fs = VirtualFS(make(tmp_path, backend=s.backend), tmp_path / "staging")  # "crash" before upload
    assert fs.read("d/f", 100, 0) == b"hello world"
    assert fs.flush_once() == 1 and not list((tmp_path / "staging").iterdir())
    assert fs.read("d/f", 5, 6) == b"world"
    fs.rename("d", "e")
    assert fs.listdir("") == ["e"] and fs.read("e/f", 5, 0) == b"hello"
    fs.write("e/f", b"J", 0); fs.flush_once()
    assert fs.read("e/f", 11, 0) == b"Jello world"
    fs.unlink("e/f")
    assert fs.listdir("e") == []
    assert list((tmp_path / "remote" / "blobs").iterdir())   # nothing destroyed

def test_vfs_offline_keeps_data(tmp_path):
    s = make(tmp_path); fs = VirtualFS(s, tmp_path / "staging")
    s.backend.fail_after = 0
    fs.create("f"); fs.write("f", b"abc", 0); fs.release("f")
    assert fs.flush_once() == 0 and fs.read("f", 3, 0) == b"abc"
    assert s.db.q("SELECT error FROM pending")[0]["error"]

def test_legacy_object_readable_and_migration_keeps_rows(tmp_path):
    import sqlite3
    old = tmp_path / "a"; old.mkdir()
    c = sqlite3.connect(old / "db")
    c.execute("CREATE TABLE files (path TEXT PRIMARY KEY,size INTEGER,mtime_ns INTEGER,sha256 TEXT,backend TEXT,object_id TEXT,metadata TEXT,synced_at TEXT)")
    c.execute("INSERT INTO files(path) VALUES ('keep')"); c.commit(); c.close()
    s = make(tmp_path)
    assert s.db.get_file("keep")
    s.backend.put(src(tmp_path, b"old data"), "old.txt", hashlib.sha256(b"old data").hexdigest())
    s.refresh()
    assert s.read(s.current()["old.txt"], 0, 99) == b"old data"

def test_recovery_key(tmp_path):
    text = export_recovery_key(KEY)
    import_recovery_key(text, tmp_path / "k")
    assert (tmp_path / "k").read_bytes() == KEY
    with pytest.raises(ValueError):
        import_recovery_key(("A" if text[0] != "A" else "B") + text[1:], tmp_path / "k2")

def test_editing_a_cloud_file_does_not_stall_the_drive(tmp_path):
    import threading
    s = make(tmp_path); fs = VirtualFS(s, tmp_path / "staging")
    fs.create("big"); fs.write("big", os.urandom(CHUNK * 3), 0); fs.release("big"); fs.flush_once()
    s.cache.evict(everything=True)
    started, release = threading.Event(), threading.Event()
    real = s.backend.get_blob
    def slow(blob_id, dest):
        started.set(); assert release.wait(10); real(blob_id, dest)
    s.backend.get_blob = slow
    fs.open("big")
    writer = threading.Thread(target=fs.write, args=("big", b"Z", 0)); writer.start()
    assert started.wait(5)
    other = threading.Thread(target=fs.listdir, args=("",)); other.start(); other.join(2)
    stalled = other.is_alive()
    release.set(); writer.join(10)
    assert not stalled and fs.read("big", 1, 0) == b"Z"


def test_upload_and_download_use_bounded_parallel_workers(tmp_path):
    import threading, time
    class SlowBackend(Counting):
        def __init__(self, root):
            super().__init__(root)
            self.active = self.peak = 0
            self.guard = threading.Lock()
        def put_blob(self, name, data):
            with self.guard:
                self.active += 1; self.peak = max(self.peak, self.active)
            try:
                time.sleep(0.025)
                return super().put_blob(name, data)
            finally:
                with self.guard: self.active -= 1
        def get_blob(self, blob_id, dest):
            with self.guard:
                self.active += 1; self.peak = max(self.peak, self.active)
            try:
                time.sleep(0.025)
                return super().get_blob(blob_id, dest)
            finally:
                with self.guard: self.active -= 1
    backend = SlowBackend(tmp_path / "remote-parallel")
    cache = ChunkCache(tmp_path / "parallel" / "cache", 1 << 30, 0)
    store = Store(backend, Database(tmp_path / "parallel" / "db"), cache, KEY,
                  CHUNK, workers=4, readahead=0)
    data = os.urandom(CHUNK * 12)
    manifest = store.upload(src(tmp_path, data, "parallel.bin"), "parallel.bin")
    upload_peak = backend.peak
    assert upload_peak > 1
    cache.evict(everything=True)
    backend.peak = 0
    target = store.materialize(manifest, tmp_path / "parallel-out")
    assert target.read_bytes() == data
    assert backend.peak > 1
    store.close()
