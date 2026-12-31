import pytest
from tdrive.compute import model_fit, runtime_info


def test_model_fit_reports_estimate(tmp_path):
    model = tmp_path / "tiny.gguf"
    model.write_bytes(b"x" * (1024 * 1024))
    report = model_fit(model, context=2048, reserve_gib=0)
    assert report["model_size_bytes"] == 1024 * 1024
    assert report["estimated_required_bytes"] > report["model_size_bytes"]
    assert report["context_tokens"] == 2048


def test_model_fit_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        model_fit(tmp_path / "missing.gguf")


def test_model_fit_rejects_bad_context(tmp_path):
    model = tmp_path / "tiny.gguf"
    model.write_bytes(b"x")
    with pytest.raises(ValueError):
        model_fit(model, context=1)


def test_runtime_list_has_known_entries():
    names = {item["name"] for item in runtime_info()}
    assert names == {"llama-server", "ollama"}
