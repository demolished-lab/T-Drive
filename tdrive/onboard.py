"""Zero-setup onboarding: one click -> phone auth -> private channel -> key -> mount.

End users never register a Telegram app or edit JSON: the distributor's api_id /
api_hash are embedded in `defaults.py`, and everything else is created on first run.
"""
from __future__ import annotations
import ctypes.util
import hashlib
import logging
import os
import platform
import sys
import subprocess
import time
import urllib.request
from pathlib import Path

from telethon.sync import TelegramClient
from telethon.tl.functions.channels import CreateChannelRequest

from .config import APP_DIR, CONFIG_PATH, Config
from .crypto import export_recovery_key, harden_private_file, load_or_create_key
from .db import Database
from .defaults import API_HASH, API_ID, WINFSP_DOWNLOAD, WINFSP_SHA256, api_credentials

log = logging.getLogger("tdrive.onboard")


class SetupError(Exception):
    """A setup problem with a message meant for the end user."""


def fuse_available() -> tuple[bool, str]:
    if os.name == "nt":
        base = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        if (base / "WinFsp" / "bin" / "winfsp-x64.dll").exists():
            return True, ""
        return False, "WinFsp is required (one-time Windows driver install)."
    libs = ("fuse", "fuse3", "osxfuse")
    if any(ctypes.util.find_library(name) for name in libs):
        return True, ""
    if sys.platform == "darwin":
        return False, "macFUSE is required: brew install macfuse"
    return False, "libfuse is required: sudo apt install libfuse3-3  (or dnf install fuse3)"


def _verified(path: Path) -> bool:
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == WINFSP_SHA256


def install_winfsp() -> bool:
    """One-time elevated WinFsp install — user approves a single UAC prompt."""
    if os.name != "nt":
        return False
    APP_DIR.mkdir(parents=True, exist_ok=True)
    msi = APP_DIR / "winfsp-installer.msi"
    try:
        if not _verified(msi):  # never trust a cached or partial file
            msi.unlink(missing_ok=True)
            print("Downloading WinFsp (one-time driver install)...", flush=True)
            urllib.request.urlretrieve(WINFSP_DOWNLOAD, msi)
            if not _verified(msi):
                msi.unlink(missing_ok=True)
                log.error("WinFsp installer failed SHA-256 verification; not installing")
                return False
        print("Approve the Windows security prompt to install WinFsp once.", flush=True)
        cmd = ("Start-Process msiexec.exe -ArgumentList "
               f"'/i \"{msi}\" /qn /norestart' -Verb RunAs -Wait -PassThru | "
               "Select-Object -ExpandProperty ExitCode")
        res = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                             capture_output=True, text=True, timeout=600)
        ok = res.returncode == 0 and res.stdout.strip() == "0"
        if ok:
            msi.unlink(missing_ok=True)
        return ok
    except Exception as exc:
        log.warning("WinFsp auto-install failed: %s", exc)
        return False


def install_fuse() -> bool:
    """Best-effort one-time libfuse install on Linux (one elevated prompt)."""
    if sys.platform != "linux" or os.geteuid() == 0:
        return False
    managers = [
        (["apt-get", "install", "-y", "libfuse3-3"], "pkexec"),
        (["dnf", "install", "-y", "fuse3-libs"], "pkexec"),
        (["pacman", "-S", "--noconfirm", "fuse3"], "pkexec"),
    ]
    for pkg, elev in managers:
        from shutil import which
        if which(pkg[0]) and which(elev):
            try:
                subprocess.run([elev] + pkg, check=True, timeout=600,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except Exception as exc:
                log.debug("FUSE auto-install failed via %s: %s", elev, exc)
    return False


def ensure_fuse(auto_install: bool = True) -> str:
    ok, hint = fuse_available()
    if ok:
        return "ok"
    if auto_install:
        if os.name == "nt" and install_winfsp():
            ok, _ = fuse_available()
            if ok:
                return "installed-winfsp"
        if sys.platform == "linux" and install_fuse():
            ok, _ = fuse_available()
            if ok:
                return "installed-libfuse"
    raise SetupError(hint)


def choose_mountpoint(cfg: Config, explicit: str | None = None) -> str:
    """Pick a free drive letter on Windows or an empty mount folder on POSIX."""
    target = explicit or cfg.drive_letter
    if os.name == "nt":
        first = target[0].upper() if len(target) >= 2 and target[1] == ":" else "T"
        letters = [first] + [c for c in "TUVWXYZABCDEFGHIJKLMNOPQRS" if c != first]
        for c in letters:
            candidate = f"{c}:"
            if not Path(candidate + os.sep).exists():
                return candidate
        raise SetupError("No free drive letter available; unmap an unused drive first.")
    p = Path(target)
    if p.exists() and not p.is_dir():
        raise SetupError(f"Mountpoint {p} is a file, not a folder.")
    if p.exists() and any(p.iterdir()):
        for i in range(2, 20):
            alt = p.parent / f"{p.name}-{i}"
            if not alt.exists() or not any(alt.iterdir()):
                p = alt
                break
        else:
            raise SetupError(f"Mountpoint {p} is not empty.")
    p.mkdir(parents=True, exist_ok=True)
    return str(p)


def ensure_key(cfg: Config) -> bytes | None:
    if not cfg.encrypt_at_rest:
        return None
    key_file = Path(cfg.encryption_key_file)
    first_run = not key_file.exists()
    key = load_or_create_key(key_file, create=True)
    copy = APP_DIR / "recovery-key.txt"
    if first_run or not copy.exists():
        copy.write_text(export_recovery_key(key) + "\n", encoding="utf-8")
        harden_private_file(copy)
        print(f"Recovery key saved to {copy} - keep a copy offline; losing it loses your files.", flush=True)
    else:
        harden_private_file(copy)
    return key


def ensure_api_credentials(cfg: Config, interactive: bool = True) -> tuple[int, str]:
    """Get Telegram API credentials without embedding anyone else's app."""
    api_id, api_hash = api_credentials()
    if api_id and api_hash:
        return int(api_id), api_hash

    if not interactive:
        raise SetupError(
            "Telegram API credentials are not configured for this install.\n"
            "Run `tdrive setup` once (or set TDRIVE_API_ID and TDRIVE_API_HASH).")

    print("\nOne-time setup (about 30 seconds). Telegram needs an API ID for this app.\n"
          "1. A browser window will open https://my.telegram.org/apps\n"
          "2. Sign in with your phone number\n"
          "3. Create an app (any name is fine) and copy api_id + api_hash\n"
          "4. Paste them here. They are saved only on this device.\n", flush=True)
    try:
        import webbrowser
        webbrowser.open("https://my.telegram.org/apps")
    except Exception:
        pass

    try:
        api_id_raw = input("api_id: ").strip()
        api_hash_raw = input("api_hash: ").strip()
    except EOFError as exc:
        raise SetupError("No console input available. Run `tdrive setup` from a terminal.") from exc
    if not api_id_raw.isdigit() or len(api_hash_raw) < 10:
        raise SetupError("Invalid api_id/api_hash. Run `tdrive setup` to try again.")
    cfg.telegram_api_id = int(api_id_raw)
    cfg.telegram_api_hash = api_hash_raw
    cfg.save()
    harden_private_file(CONFIG_PATH)
    print("API credentials saved locally.", flush=True)
    return cfg.telegram_api_id, cfg.telegram_api_hash


def ensure_session(cfg: Config, interactive: bool = True):
    api_id, api_hash = ensure_api_credentials(cfg, interactive=interactive)
    client = TelegramClient(cfg.telegram_session, api_id, api_hash)
    client.connect()
    if client.is_user_authorized():
        return client, False
    if not interactive:
        client.disconnect()
        raise SetupError("Telegram is not signed in. Run `tdrive setup` once to sign in with your phone.")
    print("\nNow sign in to Telegram (your phone number + the code Telegram sends you).\n", flush=True)
    client.start()
    print("Telegram authenticated.", flush=True)
    return client, True


def ensure_channel(client, cfg: Config) -> str:
    if cfg.telegram_channel:
        return cfg.telegram_channel
    title = f"T-Drive ({platform.node()[:24]})"
    for dialog in client.iter_dialogs():
        entity = dialog.entity
        if getattr(entity, "creator", False) and getattr(entity, "title", "") == title:
            cfg.telegram_channel = f"-100{entity.id}"
            cfg.save()
            return cfg.telegram_channel
    result = client(CreateChannelRequest(
        title=title, about="Private T-Drive cloud storage",
        megagroup=False, broadcast=True))
    cfg.telegram_channel = f"-100{result.chats[0].id}"
    cfg.save()
    print(f"Created private Telegram storage channel: {title}", flush=True)
    return cfg.telegram_channel


def ensure_ready(cfg: Config | None = None, interactive: bool = True,
                 auto_install_fuse: bool = True) -> dict:
    """Everything a fresh install needs before the drive can mount."""
    cfg = cfg or Config.load()
    fuse_status = ensure_fuse(auto_install=auto_install_fuse)
    mountpoint = choose_mountpoint(cfg)
    if mountpoint != cfg.drive_letter:
        cfg.drive_letter = mountpoint
        cfg.save()
    ensure_key(cfg)
    client, just_logged_in = ensure_session(cfg, interactive=interactive)
    try:
        channel = ensure_channel(client, cfg)
        me = client.get_me()
        tier = "premium" if getattr(me, "premium", False) else "free"
        Database(cfg.database).flag("telegram_tier", tier)
        Database(cfg.database).flag("telegram_tier_at", str(time.time()))
    finally:
        client.disconnect()
    # Best-effort hardening for sensitive local files.
    for p in [CONFIG_PATH, Path(cfg.encryption_key_file), APP_DIR / "recovery-key.txt",
              Path(str(cfg.telegram_session) + ".session")]:
        harden_private_file(p)
    return {"mountpoint": mountpoint, "channel": channel, "tier": tier,
            "just_logged_in": just_logged_in, "fuse": fuse_status}
