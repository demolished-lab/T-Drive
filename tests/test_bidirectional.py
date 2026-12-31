from tdrive.backends.local import LocalBackend
from tdrive.db import Database
from tdrive.sync import SyncEngine

def test_remote_only_file_is_hydrated(tmp_path):
    workspace = tmp_path / "workspace"; workspace.mkdir()
    backend = LocalBackend(tmp_path / "remote")
    remote_source = tmp_path / "source.bin"; remote_source.write_bytes(b"remote")
    import hashlib
    obj = backend.put(remote_source, "folder/remote.bin", hashlib.sha256(b"remote").hexdigest())
    engine = SyncEngine(workspace, backend, Database(tmp_path / "db.sqlite"))
    actions = engine.sync_bidirectional()
    assert ("download", "folder/remote.bin") in actions
    assert (workspace / "folder/remote.bin").read_bytes() == b"remote"

def test_local_only_file_is_uploaded(tmp_path):
    workspace = tmp_path / "workspace"; workspace.mkdir()
    (workspace / "local.txt").write_text("local")
    backend = LocalBackend(tmp_path / "remote")
    engine = SyncEngine(workspace, backend, Database(tmp_path / "db.sqlite"))
    actions = engine.sync_bidirectional()
    assert ("upload", "local.txt") in actions
    assert any(o.name == "local.txt" for o in backend.list_objects())
