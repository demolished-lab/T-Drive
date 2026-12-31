from __future__ import annotations
from pathlib import Path
from .local import LocalBackend
from .telegram import TelegramBackend

class BackendManager:
    """Named backend registry; local backend is always available for tests/fallback."""
    def __init__(self, config):
        self.config = config
        self._instances = {}

    def get(self, name: str):
        if name in self._instances:
            return self._instances[name]
        if name == "local":
            obj = LocalBackend(Path(self.config.cache_dir).parent / "local-backend")
        elif name == "telegram":
            try:
                obj = TelegramBackend(
                    self.config.telegram_api_id, self.config.telegram_api_hash,
                    self.config.telegram_session, self.config.telegram_channel,
                    0)
            except ImportError as exc:
                raise RuntimeError("Install Telegram support with pip install -e '.[telegram]'") from exc
        else:
            raise ValueError(f"Unknown backend: {name}")
        self._instances[name] = obj
        return obj

    def close(self):
        for backend in self._instances.values():
            close = getattr(backend, "close", None)
            if close:
                close()
