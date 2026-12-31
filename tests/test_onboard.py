import json
from pathlib import Path

import pytest

from tdrive import defaults
from tdrive.config import Config
from tdrive.onboard import SetupError, choose_mountpoint, ensure_api_credentials


def test_no_embedded_app_credentials():
    # The repo must not ship someone else's Telegram app credentials.
    assert defaults.API_ID is None
    assert defaults.API_HASH == ""


def test_api_credentials_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("TDRIVE_API_ID", "12345")
    monkeypatch.setenv("TDRIVE_API_HASH", "hash1234567890")
    assert defaults.api_credentials() == (12345, "hash1234567890")


def test_api_credentials_from_local_file(tmp_path, monkeypatch):
    monkeypatch.delenv("TDRIVE_API_ID", raising=False)
    monkeypatch.delenv("TDRIVE_API_HASH", raising=False)
    cfg = Config()
    cfg.telegram_api_id = None
    cfg.telegram_api_hash = ""
    monkeypatch.setattr(defaults, "_local_credentials_file", lambda: tmp_path / "api_credentials.json")
    monkeypatch.setattr("tdrive.config.Config.load", staticmethod(lambda: cfg))
    (tmp_path / "api_credentials.json").write_text(json.dumps({"api_id": 999, "api_hash": "cfg-hash-123456"}))
    assert defaults.api_credentials() == (999, "cfg-hash-123456")


def test_ensure_api_credentials_requires_console_when_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("TDRIVE_API_ID", raising=False)
    monkeypatch.delenv("TDRIVE_API_HASH", raising=False)
    cfg = Config()
    cfg.telegram_api_id = None
    cfg.telegram_api_hash = ""
    monkeypatch.setattr(defaults, "_local_credentials_file", lambda: tmp_path / "nope.json")
    monkeypatch.setattr("tdrive.config.Config.load", staticmethod(lambda: cfg))
    with pytest.raises(SetupError):
        ensure_api_credentials(cfg, interactive=False)


def test_choose_mountpoint_picks_free_letter(monkeypatch, tmp_path):
    cfg = Config()
    cfg.drive_letter = "T:"
    # Simulate T: exists, U: free.
    monkeypatch.setattr("tdrive.onboard.os.name", "nt")
    real_exists = Path.exists
    def fake_exists(self):
        if str(self).upper().startswith("T:"):
            return True
        if str(self).upper().startswith("U:"):
            return False
        return real_exists(self)
    monkeypatch.setattr("tdrive.onboard.Path.exists", fake_exists)
    assert choose_mountpoint(cfg) == "U:"


def test_fuse_available_platform_detection_does_not_raise(monkeypatch):
    import tdrive.onboard as onboard
    monkeypatch.setattr(onboard.os, "name", "posix")
    monkeypatch.setattr(onboard.sys, "platform", "darwin")
    monkeypatch.setattr(onboard.ctypes.util, "find_library", lambda _name: None)
    ok, hint = onboard.fuse_available()
    assert not ok
    assert "macFUSE" in hint
