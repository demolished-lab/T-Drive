"""Tests for the virtual capacity, observer watchdog, planner and integrity repair."""
import hashlib
import os
import threading
import time

import pytest

from tdrive import planner
from tdrive.backends.local import LocalBackend
from tdrive.cache import ChunkCache
from tdrive.config import Config
from tdrive.db import Database
from tdrive.observer import Observer, RateGovernor, human
from tdrive.retry import PermanentError, with_retry
from tdrive.store import Store
from tdrive.vfs import VirtualFS
from tdrive.winfsp_mount import TDriveOperations

CHUNK = 1024
KEY = b"k" * 32


def make(tmp_path, name="a", key=KEY, chunk=CHUNK, cache_max=1 << 30):
    backend = LocalBackend(tmp_path / "remote")
    cache = ChunkCache(tmp_path / name / "cache", cache_max, 0)
    store = Store(backend, Database(tmp_path / name / "db"), cache, key, chunk, readahead=0)
    return store


def src(tmp_path, data, name="f"):
    p = tmp_path / name
    p.write_bytes(data)
    return p


def cfg_for(tmp_path, **kwargs):
    cfg = Config()
    cfg.cache_dir = str(tmp_path / "cache")
    cfg.staging_dir = str(tmp_path / "staging")
    cfg.database = str(tmp_path / "db.sqlite")
    for k, v in kwargs.items():
        setattr(cfg, k, v)
    return cfg


class Disk:
    def __init__(self, free, total=100 << 30):
        self.total, self.free = total, free


def test_virtual_capacity_shows_pb_with_honest_usage(tmp_path, monkeypatch):
    store = make(tmp_path)
    cfg = cfg_for(tmp_path)
    ops = TDriveOperations(VirtualFS(store, cfg.staging_dir), 1 << 50)
    empty = ops.statfs("/")
    assert empty["f_blocks"] * 4096 == 1 << 50
    assert empty["f_bfree"] == empty["f_blocks"]
    store.upload(src(tmp_path, b"hello" * 100, "h"), "h")
    used = store.db.q("SELECT SUM(size) AS total FROM blobs")[0]["total"]
    assert used > 0
    after = ops.statfs("/")
    assert (1 << 50) - used - 4095 <= after["f_bfree"] * 4096 <= (1 << 50) - used
    assert human(1 << 50) == "1.0 PB"


def test_planner_respects_free_and_premium_caps():
    free = planner.plan_chunks(3 << 30, "free", local_free=100 << 30)
    prem = planner.plan_chunks(3 << 30, "premium", local_free=100 << 30)
    assert free["within_message_limit"] and prem["within_message_limit"]
    assert free["max_blob_size"] == 2 * (1 << 30) - planner.MARGIN
    assert prem["max_blob_size"] == 4 * (1 << 30) - planner.MARGIN
    assert free["chunk_size"] <= free["max_blob_size"]
    assert free["chunks"] * free["chunk_size"] >= 3 << 30
    tight = planner.plan_chunks(3 << 30, "free", local_free=8 << 20)
    assert tight["chunk_size"] < free["chunk_size"]


def test_watchdog_evicts_cache_then_pauses_and_resumes(tmp_path, monkeypatch):
    store = make(tmp_path)
    cfg = cfg_for(tmp_path, headroom_gb=1.0, min_free_mb=1024)
    store.upload(src(tmp_path, os.urandom(CHUNK * 4), "x"), "x")
    store.read(store.current()["x"], 0, 1)
    assert store.cache.usage() > 0
    low = [Disk(100 << 20)]
    monkeypatch.setattr("tdrive.observer.shutil.disk_usage", lambda p: low[0])
    obs = Observer(store, store.db, store.cache, cfg.staging_dir, cfg)
    snap = obs.step()
    assert snap.action == "paused-disk" and snap.cache_used == 0
    assert snap.paused and "disk" in snap.reason.lower()
    low[0] = Disk(20 << 30)
    snap = obs.step()
    assert not snap.paused and snap.action == "ok"
    assert store.db.flag("paused_auto") == "0"


def test_watchdog_soft_quota_and_manual_pause_preserved(tmp_path, monkeypatch):
    store = make(tmp_path)
    cfg = cfg_for(tmp_path, headroom_gb=0.0, remote_quota_gb=0.0)
    monkeypatch.setattr("tdrive.observer.shutil.disk_usage", lambda p: Disk(20 << 30))
    obs = Observer(store, store.db, store.cache, cfg.staging_dir, cfg)
    store.upload(src(tmp_path, b"some data" * 100, "src_quota"), "q")
    store.db.flag("paused", "1")  # manual pause
    assert obs.step().paused
    store.db.flag("paused", "0")
    cfg.remote_quota_gb = 0.000001  # ~1 KB, below uploaded data
    assert obs.step().action == "paused-quota"
    assert "quota" in store.db.flag("pause_reason").lower()


def test_rate_governor_floodwait_and_retry(tmp_path):
    db = Database(tmp_path / "db.sqlite")
    sleeps = []
    gov = RateGovernor(db, pacing_ms=0, sleep=sleeps.append)

    class Flood(Exception):
        seconds = 3

    calls = []
    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise Flood()
        return "ok"
    assert with_retry(flaky, governor=gov, sleep=lambda s: None) == "ok"
    assert float(db.flag("rate_wait_until")) > time.time()
    assert float(db.flag("pacing_ms")) > 0
    assert any(s >= 3 for s in sleeps)
    stop = threading.Event()
    stop.set()
    gov.wait(stop)  # interruptible, returns immediately


def test_chunk_dedupe_and_remote_usage(tmp_path):
    store = make(tmp_path, key=None)  # plaintext so identical chunks share ciphertext
    b1, b2, b3 = os.urandom(CHUNK), os.urandom(CHUNK), os.urandom(CHUNK)
    store.upload(src(tmp_path, b1 + b2, "src_a"), "a")
    before = store.db.q("SELECT SUM(size) AS total FROM blobs")[0]["total"]
    n_before = len(store.db.q("SELECT sha256 FROM blobs"))
    store.upload(src(tmp_path, b1 + b3, "src_b"), "b")
    after = store.db.q("SELECT SUM(size) AS total FROM blobs")[0]["total"]
    n_after = len(store.db.q("SELECT sha256 FROM blobs"))
    assert n_after - n_before == 2  # one new chunk + one manifest, b1 reused
    assert after - before < CHUNK * 2


def test_audit_repairs_from_intact_parent_revision(tmp_path):
    store = make(tmp_path)
    v1, v2 = os.urandom(CHUNK * 3), os.urandom(CHUNK * 3)
    store.upload(src(tmp_path, v1, "v1"), "f")
    head = store.upload(src(tmp_path, v2, "v2"), "f", parent=store.current()["f"]["rev"])
    blob = tmp_path / "remote" / "blobs" / head["chunks"][1]["id"]
    blob.unlink()  # simulate a lost Telegram chunk message
    store.cache.evict(everything=True)
    result = store.audit(repair=True)
    assert result == {"checked": 1, "repaired": 1, "broken": 0}
    assert store.current()["f"]["sha256"] == hashlib.sha256(v1).hexdigest()
    assert store.materialize(store.current()["f"], tmp_path / "out").read_bytes() == v1
