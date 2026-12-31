"""One-click detached mount launcher (start / stop / status).

Starts `tdrive.cli mount` in a process detached from the launcher/consumer
console so the drive stays mounted after the shortcut window closes.
"""
from __future__ import annotations
import os
import subprocess
import sys
import time
from pathlib import Path

from .config import APP_DIR, Config
from .db import Database
from .observer import Observer, human
from .onboard import SetupError, ensure_ready

ROOT = Path(__file__).resolve().parents[1]
PID_FILE = APP_DIR / "mount.pid"
LOG_FILE = APP_DIR / "mount.log"


def _cmdline(pid: int) -> str:
    if os.name != "nt":
        try:
            return Path(f"/proc/{pid}/cmdline").read_text(errors="replace")
        except OSError:
            return ""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
            text=True, timeout=15, stderr=subprocess.DEVNULL)
        return out.strip()
    except Exception:
        return ""


def _pid() -> int:
    try:
        return int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return 0


def _running() -> int:
    pid = _pid()
    if not pid:
        return 0
    cmd = _cmdline(pid)
    return pid if "tdrive.cli" in cmd and "mount" in cmd else 0


def _drive_root(drive: str) -> Path:
    return Path(drive + os.sep if drive.endswith(":") else drive)


def _summary(cfg: Config) -> str:
    db = Database(cfg.database)
    snap = Observer(None, db, None, cfg.staging_dir, cfg).sample()
    return (f"  Advertised: {human(snap.virtual_total)}   "
            f"Remote used: {human(snap.remote_used)} ({snap.tier})   "
            f"Local free: {human(snap.local_free)}\n"
            f"  Watchdog: {'PAUSED — ' + snap.reason if snap.paused else 'active'}")


def start() -> int:
    cfg = Config.load()
    root = _drive_root(cfg.drive_letter)
    if root.exists():
        print(f"T-Drive {cfg.drive_letter} is already mounted.")
        print(_summary(cfg))
        return 0
    pid = _running()
    if pid:
        print(f"Mount process PID {pid} already running; waiting for {cfg.drive_letter}...")
    else:
        try:
            info = ensure_ready(cfg, interactive=True)
        except SetupError as exc:
            print(f"T-Drive setup: {exc}", file=sys.stderr)
            return 1
        if info["just_logged_in"] or info["fuse"] == "installed-winfsp":
            print("First-time setup complete.", flush=True)
        cfg = Config.load()
        root = _drive_root(cfg.drive_letter)
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe") if os.name == "nt" else None
        hidden = pythonw is not None and pythonw.exists()
        cmd = [str(pythonw if hidden else exe), "-m", "tdrive.cli", "mount"]
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            if not hidden:
                flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            flags = getattr(subprocess, "START_NEW_SESSION", 0)
        APP_DIR.mkdir(parents=True, exist_ok=True)
        log = open(LOG_FILE, "ab")
        proc = subprocess.Popen(cmd, cwd=str(ROOT), stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT,
                                creationflags=flags, close_fds=True,
                                start_new_session=(os.name != "nt"))
        log.close()
        PID_FILE.write_text(str(proc.pid))
        print(f"Starting T-Drive mount (PID {proc.pid})...")
        pid = proc.pid
    for _ in range(60):  # up to 30 s
        if root.exists():
            print(f"T-Drive {cfg.drive_letter} is ready.")
            print(_summary(cfg))
            return 0
        if not _running():
            tail = LOG_FILE.read_text(errors="replace")[-1500:] if LOG_FILE.exists() else ""
            print(f"Mount failed. Log tail:\n{tail}", file=sys.stderr)
            return 1
        time.sleep(0.5)
    print(f"Timed out waiting for {cfg.drive_letter}; see {LOG_FILE}", file=sys.stderr)
    return 1


def stop() -> int:
    Config.load()
    pid = _running()
    if pid:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        else:
            import signal
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        PID_FILE.unlink(missing_ok=True)
        print(f"Stopped T-Drive mount (PID {pid}).")
    else:
        PID_FILE.unlink(missing_ok=True)
        print("No T-Drive mount process running.")
    return 0


def status() -> int:
    cfg = Config.load()
    root = _drive_root(cfg.drive_letter)
    print(f"T-Drive {cfg.drive_letter}: {'MOUNTED' if root.exists() else 'not mounted'}  "
          f"(process PID {_running() or 'none'})")
    print(_summary(cfg))
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "start"
    return {"start": start, "stop": stop, "status": status}.get(cmd, start)()


if __name__ == "__main__":
    raise SystemExit(main())
