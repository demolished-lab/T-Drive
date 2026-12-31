from tdrive.backends.local import LocalBackend
from tdrive.db import Database
from tdrive.sync import SyncEngine

def test_upload_and_download(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = workspace / "hello.txt"
    source.write_text("hello tdrive")
    backend = LocalBackend(tmp_path / "remote")
    engine = SyncEngine(workspace, backend, Database(tmp_path / "db.sqlite"))
    uploaded = engine.upload_file(source)
    source.unlink()
    restored = engine.download(uploaded, "hello.txt")
    assert restored.read_text() == "hello tdrive"
