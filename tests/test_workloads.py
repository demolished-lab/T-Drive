from pathlib import Path
import pytest
from tdrive.workloads import WorkloadManager

class FakeStore:
    def current(self):
        return {"AI/models/test.gguf": {"size": 123, "sha256": "abc", "rev": "r1"}}
    def materialize(self, manifest, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"model")
        return target

def test_model_catalog_and_prepare(tmp_path):
    manager = WorkloadManager(FakeStore(), tmp_path)
    assert manager.models()[0]["name"] == "test.gguf"
    target = manager.prepare_model("test.gguf")
    assert target.read_bytes() == b"model"

def test_model_name_traversal_rejected(tmp_path):
    manager = WorkloadManager(FakeStore(), tmp_path)
    with pytest.raises(ValueError):
        manager.prepare_model("../secret")

def test_creative_workspace_template(tmp_path):
    manager = WorkloadManager(None, tmp_path)
    root = manager.create_workspace("video", "short-film")
    assert (root / "footage").is_dir()
    assert (root / "exports").is_dir()
    assert (root / ".tdrive-workspace.json").is_file()

def test_unknown_workspace_kind(tmp_path):
    manager = WorkloadManager(None, tmp_path)
    with pytest.raises(ValueError):
        manager.create_workspace("unknown", "x")
