from tdrive.crypto import encrypt_bytes, decrypt_bytes

def test_roundtrip():
    key = b"x" * 32
    original = b"secret file bytes" * 100
    assert decrypt_bytes(encrypt_bytes(original, key), key) == original

import os

import pytest

from tdrive.crypto import import_recovery_key, load_or_create_key


def test_key_file_is_private_on_posix(tmp_path):
    path = tmp_path / "private" / "master.key"
    key = load_or_create_key(path)
    assert len(key) == 32
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0


def test_existing_key_permissions_are_restricted_on_posix(tmp_path):
    path = tmp_path / "master.key"
    path.write_bytes(b"k" * 32)
    path.chmod(0o644)
    assert load_or_create_key(path) == b"k" * 32
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0


def test_recovery_import_is_atomic_and_private(tmp_path):
    key = b"r" * 32
    path = tmp_path / "nested" / "master.key"
    import_recovery_key(__import__("tdrive.crypto", fromlist=["export_recovery_key"]).export_recovery_key(key), path)
    assert path.read_bytes() == key
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0


def test_unseal_rejects_truncated_payload():
    from tdrive.crypto import unseal
    with pytest.raises(ValueError, match="truncated"):
        unseal(b"short", b"k" * 32, b"aad")
