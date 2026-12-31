"""One-shot installer: Python deps + desktop click-to-start shortcut.

Usage: `python scripts/install.py` (Python 3.11+). After this, the user only
double-clicks T-Drive on their desktop and signs in with their phone number.
"""
from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def venv_python() -> Path:
    exe = VENV / "Scripts" / "python.exe" if os.name == "nt" else VENV / "bin" / "python"
    if not exe.exists():
        run([sys.executable, "-m", "venv", VENV])
    return exe


def shortcut_windows():
    py = VENV / "Scripts" / "python.exe"
    if not (py.exists() and (VENV / "Scripts" / "pythonw.exe").exists()):
        return
    ps = f"""
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut('{Path.home() / "Desktop" / "T-Drive.lnk"}')
$s.TargetPath = '{ROOT / "scripts" / "start_tdrive.bat"}'
$s.WorkingDirectory = '{ROOT}'
$s.IconLocation = 'C:\\Windows\\System32\\shell32.dll,273'
$s.Description = 'Click to start T-Drive cloud storage (1 PB virtual drive backed by Telegram)'
$s.Save()
"""
    run(["powershell", "-NoProfile", "-Command", ps])


def shortcut_posix():
    desktop = Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    py = VENV / "bin" / "python"
    launcher = ROOT / "scripts" / "start_tdrive.sh"
    launcher.write_text(f"""#!/usr/bin/env bash
cd "{ROOT}"
exec "{py}" -m tdrive.launcher start
""", encoding="utf-8")
    launcher.chmod(0o755)
    entry = desktop / "T-Drive.desktop"
    entry.write_text(
        "[Desktop Entry]\nType=Application\nName=T-Drive\n"
        "Comment=Click to start Telegram-backed cloud storage\n"
        f"Exec={launcher}\nPath={ROOT}\nTerminal=true\n"
        "Icon=drive-harddisk\nCategories=Utility;Network;\n", encoding="utf-8")
    try:
        entry.chmod(0o755)
    except OSError:
        pass


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("T-Drive needs Python 3.11 or newer.")
    py = venv_python()
    run([py, "-m", "pip", "install", "--upgrade", "pip"])
    run([py, "-m", "pip", "install", "-e", ".[telegram,mount]"])
    if os.name == "nt":
        shortcut_windows()
    else:
        shortcut_posix()
    print("\nT-Drive is installed. Now double-click 'T-Drive' on your Desktop\n"
          "and sign in with your phone number — nothing else to configure.", flush=True)


if __name__ == "__main__":
    main()
