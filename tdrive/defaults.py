"""Telegram API credential resolution.

Telegram MTProto clients need an api_id/api_hash. This project does NOT ship
someone else's registered app credentials. Each install uses credentials from:
  1. TDRIVE_API_ID / TDRIVE_API_HASH environment variables, or
  2. the local config.json (saved once during first-run setup), or
  3. an optional distributor-provided local `api_credentials.json` placed next
     to config.json (never committed).

The first-run setup can collect these values once and store them locally.
"""
from __future__ import annotations
import json
import os
from pathlib import Path

API_ID = None
API_HASH = ""

WINFSP_DOWNLOAD = "https://github.com/winfsp/winfsp/releases/download/v2.2/winfsp-2.2.26323.msi"
# Published on the official release page. Change together with the URL.
WINFSP_SHA256 = "36ce01f9eedbbe6842b7fb4bedc79d7d4f71983e8aceb6877b46a07b331c7e19"


def _local_credentials_file() -> Path:
    from .config import APP_DIR
    return APP_DIR / "api_credentials.json"


def api_credentials():
    """Return (api_id, api_hash) or (None, ''). Never falls back to a stranger's app."""
    api_id = os.environ.get("TDRIVE_API_ID")
    api_hash = os.environ.get("TDRIVE_API_HASH")
    if api_id and api_hash:
        return int(api_id), api_hash.strip()

    from .config import Config
    cfg = Config.load()
    if cfg.telegram_api_id and cfg.telegram_api_hash:
        return int(cfg.telegram_api_id), cfg.telegram_api_hash.strip()

    cred = _local_credentials_file()
    if cred.exists():
        try:
            data = json.loads(cred.read_text(encoding="utf-8"))
            if data.get("api_id") and data.get("api_hash"):
                return int(data["api_id"]), str(data["api_hash"]).strip()
        except Exception:
            pass
    return (None, "")
