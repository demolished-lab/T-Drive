"""AES-256-GCM helpers, key file handling and recovery keys."""
from __future__ import annotations
import base64, hashlib, os, subprocess, tempfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"TDRV1"

def harden_private_file(path: str | Path) -> None:
    p = Path(path)
    if not p.exists():
        return
    if os.name != "nt":
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
        return
    # Best-effort Windows hardening: restrict to current user.
    user = os.environ.get("USERNAME")
    if not user:
        return
    try:
        subprocess.run(["icacls", str(p), "/inheritance:r", "/grant:r", f"{user}:(R,W)"],
                       capture_output=True, text=True, timeout=10, check=False)
    except Exception:
        pass


def load_or_create_key(path: str | Path, create: bool = True) -> bytes:
    p = Path(path)
    if not p.exists():
        if not create:
            raise FileNotFoundError(f"Encryption key missing: {p}")
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(AESGCM.generate_key(bit_length=256))
            f.flush(); os.fsync(f.fileno())
    # Keep existing key files private; Windows uses best-effort ACL restriction.
    harden_private_file(p)
    key = p.read_bytes()
    if len(key) != 32:
        raise ValueError("Encryption key file is invalid; expected 32 bytes.")
    return key

def key_id(key: bytes) -> str:
    return hashlib.sha256(b"tdrive-key-id" + key).hexdigest()[:16]

def seal(data: bytes, key: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, aad)

def unseal(blob: bytes, key: bytes, aad: bytes) -> bytes:
    if len(key) != 32:
        raise ValueError("Invalid AES-256 key length.")
    if len(blob) < 12 + 16:
        raise ValueError("Encrypted payload is truncated.")
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad)

def encrypt_bytes(data: bytes, key: bytes) -> bytes:
    return MAGIC + seal(data, key, MAGIC)

def decrypt_bytes(blob: bytes, key: bytes) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 28:
        raise ValueError("Not a valid T-Drive encrypted payload.")
    return unseal(blob[len(MAGIC):], key, MAGIC)

def export_recovery_key(key: bytes) -> str:
    body = base64.b32encode(key + hashlib.sha256(key).digest()[:4]).decode().rstrip("=")
    return "-".join(body[i:i + 4] for i in range(0, len(body), 4))

def import_recovery_key(text: str, path: str | Path) -> None:
    body = "".join(text.split()).replace("-", "").upper()
    raw = base64.b32decode(body + "=" * (-len(body) % 8))
    key, check = raw[:32], raw[32:]
    if len(key) != 32 or hashlib.sha256(key).digest()[:4] != check:
        raise ValueError("Recovery key is mistyped or incomplete.")
    p = Path(path)
    if p.exists() and p.read_bytes() != key:
        raise FileExistsError(f"A different key already exists at {p}; move it aside first.")
    p.parent.mkdir(parents=True, exist_ok=True)
    # Write atomically so interruption cannot leave a partial master key.
    fd, temp_name = tempfile.mkstemp(prefix=f".{p.name}.", dir=str(p.parent))
    temp = Path(temp_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(key)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, p)
        harden_private_file(p)
    except Exception:
        try:
            temp.unlink(missing_ok=True)
        finally:
            raise
