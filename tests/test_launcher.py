"""Smoke tests for the one-click launcher helpers."""
from tdrive.launcher import _drive_root, _summary, status
from tdrive.config import Config


def test_summary_handles_missing_cache(tmp_path):
    cfg = Config()
    cfg.cache_dir = str(tmp_path / "cache")
    cfg.staging_dir = str(tmp_path / "staging")
    cfg.database = str(tmp_path / "db.sqlite")
    text = _summary(cfg)
    assert "1.0 PB" in text and "Watchdog" in text


def test_status_reports_drive_letter(capsys):
    assert status() == 0
    assert "T-Drive T:" in capsys.readouterr().out


def test_drive_root():
    assert str(_drive_root("T:")) == "T:\\"
