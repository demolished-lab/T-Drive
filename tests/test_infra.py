import json
import threading
from pathlib import Path
import pytest
from tdrive.infra import Infrastructure, safe_name


def test_safe_name_rejects_traversal():
    for value in ("../x", "a/b", "a\\b", "", ".."):
        with pytest.raises(ValueError): safe_name(value)


def test_static_deploy_and_serve(tmp_path):
    source = tmp_path / "site"
    source.mkdir()
    (source / "index.html").write_text("<h1>Hello T-Drive</h1>")
    infra = Infrastructure(tmp_path / "workspace")
    target = infra.deploy_static(source, "demo-site")
    assert (target / "public" / "index.html").read_text() == "<h1>Hello T-Drive</h1>"
    server = infra.serve_static("demo-site", "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/") as r:
            assert b"Hello T-Drive" in r.read()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    assert infra.list_apps()[0]["type"] == "static"


def test_static_deploy_refuses_symlinks(tmp_path):
    source = tmp_path / "site"
    source.mkdir()
    outside = tmp_path / "secret"
    outside.write_text("secret")
    try:
        (source / "leak").symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"symlink not permitted in this environment: {exc}")
    with pytest.raises(ValueError): Infrastructure(tmp_path / "ws").deploy_static(source, "bad")


def test_service_manifest_and_cwd_guard(tmp_path):
    infra = Infrastructure(tmp_path / "ws")
    app = infra.create_service("demo", ["python", "-V"], port=9000)
    m = json.loads((app / "tdrive-app.json").read_text())
    assert m["command"] == ["python", "-V"] and m["port"] == 9000
    with pytest.raises(ValueError): infra.create_service("bad", ["python", "-V"], cwd="../")
    with pytest.raises(ValueError): infra.create_service("badport", ["python"], port=70000)


def test_service_start_stop(tmp_path):
    infra = Infrastructure(tmp_path / "ws")
    infra.create_service("short", ["python", "-c", "import time; time.sleep(30)"])
    result = infra.start_service("short")
    assert result["pid"] > 0
    assert infra.list_apps()[0]["running"] is True
    assert infra.stop_service("short") is True
