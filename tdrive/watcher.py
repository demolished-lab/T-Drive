from __future__ import annotations
import threading
from .sync import SyncEngine

class SyncWatcher:
    """Polling watcher with debounce; avoids a hard dependency on watchdog."""
    def __init__(self, engine: SyncEngine, interval: int = 30):
        self.engine, self.interval = engine, max(5, interval)
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="TDriveSync")
        self._thread.start()

    def _run(self):
        while not self._stop.wait(self.interval):
            try:
                self.engine.sync_bidirectional()
            except Exception:
                # Errors are surfaced through the UI/log in a later iteration.
                pass

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.interval + 2)
