"""Capture real CLI output for documentation/brand terminal screenshots.

Runs the installed T-Drive CLI in this repository and writes exact stdout/stderr
to docs/assets/terminal/*.txt. No output is invented or edited.
"""
from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets" / "terminal"
OUT.mkdir(parents=True, exist_ok=True)

COMMANDS = {
    "help": [sys.executable, "-m", "tdrive.cli", "--help"],
    "status": [sys.executable, "-m", "tdrive.cli", "status"],
    "doctor": [sys.executable, "-m", "tdrive.cli", "doctor"],
    "ops-dashboard": [sys.executable, "-m", "tdrive.cli", "ops-dashboard"],
}

def main():
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["COLUMNS"] = "120"
    for name, cmd in COMMANDS.items():
        p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        text = f"$ {' '.join(Path(c).name if i == 0 else c for i, c in enumerate(cmd))}\n"
        text += p.stdout
        if p.stderr:
            # Keep warnings, but strip noisy telethon connection chatter if any.
            lines = [ln for ln in p.stderr.splitlines()
                     if "telethon.network" not in ln and "Connecting to" not in ln
                     and "Connection to" not in ln]
            if lines:
                text += "\n" + "\n".join(lines)
        text += f"\n[exit {p.returncode}]\n"
        (OUT / f"{name}.txt").write_text(text, encoding="utf-8")
        print(name, "exit", p.returncode, "chars", len(text))

if __name__ == "__main__":
    main()
