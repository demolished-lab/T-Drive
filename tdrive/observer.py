"""Observer watchdog: makes the advertised 1 PB drive honest and safe.

The virtual drive advertises a large capacity (like Tele2Drive). This observer
watches the *real* limits — local staging headroom, cache size, pending backlog,
Telegram FloodWait windows, and remote usage vs the optional soft quota — and
enforces them gracefully: evict cache, pace requests, and pause uploads with a
clear reason instead of silently filling C: or failing mid-copy.

All telemetry and pause reasons live in SQLite so the CLI/GUI can report the
truth behind the big number.
"""
from __future__ import annotations
import json
import logging
import shutil
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger("tdrive.observer")

PB = 1 << 50
GiB = 1 << 30
MiB = 1 << 20


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


@dataclass
class Snapshot:
    virtual_total: int
    virtual_free: int
    local_free: int
    local_total: int
    cache_used: int
    cache_budget: int
    pending_count: int
    pending_bytes: int
    remote_used: int
    remote_quota: int
    tier: str
    rate_wait_until: float
    paused: bool
    reason: str
    action: str
    ts: float


class RateGovernor:
    """Paces Telegram calls and sleeps through FloodWait windows."""

    def __init__(self, db, pacing_ms: int = 0, sleep=time.sleep):
        self.db, self.pacing_ms, self.sleep = db, pacing_ms, sleep
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self, stop=None):
        with self._lock:
            now = time.time()
            until = float(self.db.flag("rate_wait_until") or 0)
            interval = max(self.pacing_ms, float(self.db.flag("pacing_ms") or 0)) / 1000
            delay = max(0.0, until - now, self._last + interval - now)
            if delay > 0:
                if stop is not None and hasattr(stop, "wait"):
                    if stop.wait(delay):
                        return
                else:
                    self.sleep(delay)
            self._last = time.time()

    def on_flood(self, seconds: int):
        """Called on FloodWaitError: stop hammering and raise adaptive pacing."""
        self.db.flag("rate_wait_until", str(time.time() + seconds + 1))
        cur = float(self.db.flag("pacing_ms") or 0)
        self.db.flag("pacing_ms", str(min(2000, max(cur * 1.5, 250))))
        log.warning("FloodWait %ss: pacing raised to %.0f ms", seconds, min(2000, max(cur * 1.5, 250)))

    def relax(self):
        """Successful calls slowly decay adaptive pacing back toward the configured floor."""
        cur = float(self.db.flag("pacing_ms") or 0)
        if cur > self.pacing_ms:
            self.db.flag("pacing_ms", str(max(self.pacing_ms, cur * 0.9)))


class Observer:
    def __init__(self, store, db, cache, staging, cfg=None):
        self.store, self.db, self.cache = store, db, cache
        self.staging = Path(staging)
        self.cfg = cfg

    def _disk(self):
        self.staging.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(self.staging)

    def remote_used_bytes(self) -> int:
        rows = self.db.q("SELECT COALESCE(SUM(size),0) AS total FROM blobs")
        return int(rows[0]["total"]) if rows else 0

    def sample(self) -> Snapshot:
        disk = self._disk()
        cfg = self.cfg
        virtual_total = int((cfg.virtual_capacity_pb if cfg else 1.0) * PB) or PB
        remote_used = self.remote_used_bytes()
        pending = self.db.q("SELECT staged FROM pending")
        pending_bytes = 0
        for row in pending:
            try:
                pending_bytes += Path(row["staged"]).stat().st_size
            except OSError:
                pass
        paused = self.db.flag("paused") == "1"
        reason = self.db.flag("pause_reason") if paused else ""
        return Snapshot(
            virtual_total=virtual_total,
            virtual_free=max(0, virtual_total - remote_used),
            local_free=disk.free,
            local_total=disk.total,
            cache_used=self.cache.usage() if self.cache is not None else 0,
            cache_budget=(cfg.cache_max_mb << 20) if cfg else (4096 << 20),
            pending_count=len(pending),
            pending_bytes=pending_bytes,
            remote_used=remote_used,
            remote_quota=int((cfg.remote_quota_gb if cfg else 0.0) * GiB),
            tier=self.db.flag("telegram_tier") or "unknown",
            rate_wait_until=float(self.db.flag("rate_wait_until") or 0),
            paused=paused,
            reason=reason,
            action="ok",
            ts=time.time(),
        )

    def _auto_pause(self, reason: str):
        if self.db.flag("pause_reason") != reason:
            log.warning("Watchdog pausing uploads: %s", reason)
        self.db.flag("paused_auto", "1")
        self.db.flag("pause_reason", reason)
        self.db.flag("paused", "1")

    def _auto_resume(self):
        if self.db.flag("paused") == "1" and self.db.flag("paused_auto") != "1":
            return  # user paused manually; never override
        self.db.flag("paused_auto", "0")
        self.db.flag("pause_reason", "")
        self.db.flag("paused", "0")
        log.info("Watchdog resumed uploads")

    def _maintenance(self):
        # Remove stale upload snapshots left by crashes.
        for p in self.staging.glob("snap-*"):
            try:
                if time.time() - p.stat().st_mtime > 3600:
                    p.unlink(missing_ok=True)
            except OSError:
                pass

    def step(self) -> Snapshot:
        """One observation/control cycle. Returns the resulting snapshot."""
        cfg = self.cfg
        now = time.time()
        hard_floor = ((cfg.min_free_mb if cfg else 2048) * MiB)
        headroom = ((cfg.headroom_gb if cfg else 4.0) * GiB)
        self._maintenance()
        snap = self.sample()
        action = "ok"

        if snap.rate_wait_until > now:
            until = time.strftime("%H:%M:%S", time.localtime(snap.rate_wait_until))
            self._auto_pause(f"Telegram rate limit; retry after {until}")
            action = "floodwait"
        elif snap.local_free < headroom:
            self.cache.evict(everything=True)
            snap = self.sample()
            action = "evict-cache"
            if snap.local_free < hard_floor:
                self._auto_pause(f"Low local disk space ({human(snap.local_free)} free); free space to resume")
                action = "paused-disk"
            else:
                self._auto_resume()
        elif snap.remote_quota and snap.remote_used >= snap.remote_quota:
            self._auto_pause(f"Soft remote quota reached ({human(snap.remote_used)} / {human(snap.remote_quota)})")
            action = "paused-quota"
        elif self.db.flag("paused_auto") == "1":
            self._auto_resume()

        snap = self.sample()
        snap.action = action
        self.db.flag("observer_status", json.dumps(asdict(snap)))
        return snap
