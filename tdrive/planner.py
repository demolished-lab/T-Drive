"""Adaptive chunk planning and Telegram account-tier detection.

Free accounts accept up to 2 GiB per message/document, Premium up to 4 GiB.
T-Drive stays far below both, and adapts chunk size to file size and local
headroom so big files split invisibly and play as one file on the drive.
"""
from __future__ import annotations
import logging
import time

log = logging.getLogger("tdrive.planner")

MiB = 1 << 20
GiB = 1 << 30
ALIGN = 64 << 10
MARGIN = 32 * MiB  # safety margin under the per-message cap

TIER_LIMITS = {"free": 2 * GiB, "premium": 4 * GiB, "unknown": 1900 * MiB}


def max_blob_size(tier: str) -> int:
    return TIER_LIMITS.get(tier, TIER_LIMITS["unknown"]) - MARGIN


def detect_tier(backend, db=None, max_age_s: int = 86400) -> str:
    """Return 'free', 'premium' or 'unknown'; refresh at most once a day."""
    if db is not None:
        cached = db.q("SELECT v FROM kv WHERE k='telegram_tier'")
        stamp = db.q("SELECT v FROM kv WHERE k='telegram_tier_at'")
        if cached and stamp and time.time() - float(stamp[0]["v"]) < max_age_s:
            return cached[0]["v"]
    getter = getattr(backend, "account_tier", None)
    try:
        tier = getter() if callable(getter) else "unknown"
    except Exception as exc:
        log.debug("Could not detect Telegram tier: %s", exc)
        tier = "unknown"
    if tier not in TIER_LIMITS:
        tier = "unknown"
    if db is not None:
        db.flag("telegram_tier", tier)
        db.flag("telegram_tier_at", str(time.time()))
    return tier


def plan_chunks(size: int, tier: str = "unknown", local_free: int = 0,
                configured: int = 0) -> dict:
    """Pick a chunk size that respects the provider cap and local disk headroom."""
    limit = max_blob_size(tier)
    if configured > 0:
        # Explicit test/user setting: honour it (only capped by the provider limit).
        chunk = min(configured, limit)
    else:
        chunk = 4 * MiB if size < GiB else 8 * MiB if size < 8 * GiB else 16 * MiB
        if local_free > 0:
            # Never split a file into so few giant parts that staging could not hold them.
            chunk = min(chunk, max(256 << 10, local_free // 8))
        chunk = min(chunk, limit)
        chunk = max(ALIGN, (chunk // ALIGN) * ALIGN)
    count = 0 if size == 0 else (size + chunk - 1) // chunk
    return {"chunk_size": chunk, "chunks": count, "max_blob_size": limit,
            "tier": tier, "within_message_limit": chunk <= limit}
