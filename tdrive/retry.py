"""Exponential backoff with full jitter, adaptive pacing and FloodWait autopilot."""
import logging, random, time

log = logging.getLogger("tdrive.retry")

class PermanentError(Exception):
    """An error retrying cannot fix (missing chunk, failed authentication)."""


def _pause(seconds, sleep, stop=None):
    """Interruptible wait so unmount/terminate does not hang on a long FloodWait."""
    if stop is not None and hasattr(stop, "wait"):
        if stop.wait(seconds):
            return True
        return False
    sleep(seconds)
    return False


def with_retry(fn, attempts=5, base=1.0, cap=60.0, max_flood=86400,
               sleep=time.sleep, governor=None, stop=None):
    failures, flood_total = 0, 0
    while True:
        if governor is not None:
            if _pause(0, sleep, stop):
                raise InterruptedError("Stopped")
            governor.wait(stop)
        try:
            result = fn()
            if governor is not None:
                governor.relax()
            return result
        except PermanentError:
            raise
        except Exception as exc:
            wait = getattr(exc, "seconds", None)  # telethon FloodWaitError
            if wait is not None and type(exc).__name__.startswith("Flood"):
                flood_total += wait
                if governor is not None:
                    governor.on_flood(wait)
                if flood_total > max_flood or _pause(wait + 1, sleep, stop):
                    raise
                continue
            failures += 1
            if failures >= attempts:
                raise
            delay = random.uniform(0, min(cap, base * 2 ** failures))
            log.warning("Attempt %d failed (%s); retrying in %.1fs", failures, exc, delay)
            if _pause(delay, sleep, stop):
                raise
