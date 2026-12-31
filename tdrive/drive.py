from __future__ import annotations
import os, subprocess
from pathlib import Path

def mount_workspace(workspace: Path, drive_letter: str = "T:") -> str:
    if os.name != "nt":
        raise RuntimeError("Drive-letter mounting is supported on Windows only.")
    letter = drive_letter.rstrip(":") + ":"
    result = subprocess.run(["subst", letter, str(workspace)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout or "subst failed")
    return letter

def unmount_workspace(drive_letter: str = "T:") -> None:
    if os.name != "nt":
        raise RuntimeError("Drive-letter mounting is supported on Windows only.")
    subprocess.run(["subst", drive_letter.rstrip(":") + ":", "/D"], check=True)
