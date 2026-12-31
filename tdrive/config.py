from __future__ import annotations
import json
import tempfile
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from platformdirs import user_data_dir
from .defaults import API_ID, API_HASH

APP_DIR = Path(user_data_dir("T-Drive", "T-Drive"))
CONFIG_PATH = APP_DIR / "config.json"

DEFAULT_MOUNT = "T:" if os.name == "nt" else str(Path.home() / "T-Drive")

@dataclass
class Config:
    drive_letter: str = DEFAULT_MOUNT
    workspace: str = str(APP_DIR / "workspace")
    cache_dir: str = str(APP_DIR / "cache")
    staging_dir: str = str(APP_DIR / "staging")
    database: str = str(APP_DIR / "tdrive.sqlite3")
    active_backend: str = "telegram"
    telegram_api_id: int | None = API_ID
    telegram_api_hash: str = API_HASH
    telegram_session: str = str(APP_DIR / "telegram_session")
    telegram_channel: str = ""
    chunk_size_mb: int = 0  # 0 = automatic (adaptive 4/8/16 MiB)
    cache_max_mb: int = 4096
    min_free_mb: int = 2048
    transfer_workers: int = 4
    encrypt_at_rest: bool = True
    encryption_key_file: str = str(APP_DIR / "master.key")
    sync_interval_seconds: int = 60
    # Virtual drive capacity shown by Windows (1 PB by default). The observer
    # watchdog enforces real local/quota limits so the number stays honest.
    virtual_capacity_pb: float = 1.0
    remote_quota_gb: float = 0.0  # 0 = no soft quota (still honours Telegram limits)
    headroom_gb: float = 4.0      # local free space to keep clear during copies
    observer_interval_s: int = 2
    pacing_ms: int = 0            # 0 = adaptive pacing from FloodWait history
    verify_interval_min: int = 30
    streaming_upload: bool = False  # opt-in: stream new sequential writes with small local buffer (no full local staging)

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "Config":
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            cfg = cls()
            cfg.save(path)
            return cfg
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        allowed = set(cls.__dataclass_fields__)
        cfg = cls(**{k: v for k, v in data.items() if k in allowed})
        if cfg.chunk_size_mb > 64:  # v0.2 default (1900) would defeat ranged reads
            cfg.chunk_size_mb = 0
        return cfg

    def save(self, path: Path = CONFIG_PATH) -> None:
        """Persist configuration atomically; restrict permissions on POSIX."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self), indent=2) + "\n"
        fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
        temp = Path(temp_name)
        try:
            if os.name != "nt":
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
            if os.name != "nt":
                os.chmod(path, 0o600)
        except Exception:
            try:
                temp.unlink(missing_ok=True)
            finally:
                raise
