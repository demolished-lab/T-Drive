import json
import subprocess
from pathlib import Path

import pytest

from tdrive.containers import ContainerManager, ContainerError


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        if cmd[1] == "run":
            return subprocess.CompletedProcess(cmd, 0, "abc123\n", "")
        if cmd[1] == "ps":
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"ID": "abc", "Names": "demo", "State": "running"}) + "\n", "")
        if cmd[1] == "inspect":
            payload = [{"Id": "abc", "State": {"Status": "running", "Running": True,
                                                    "Health": {"Status": "healthy"}}, "RestartCount": 1}]
            return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")
        return subprocess.CompletedProcess(cmd, 0, "ok\n", "")


def manager(tmp_path, monkeypatch):
    monkeypatch.setattr("tdrive.containers.shutil.which", lambda name: "/usr/bin/docker")
    fake = FakeRunner()
    return ContainerManager(tmp_path, runner=fake), fake


def test_container_run_defaults_loopback_and_safe_args(tmp_path, monkeypatch):
    mgr, fake = manager(tmp_path, monkeypatch)
    result = mgr.run("web", "nginx:alpine", ports=["8080:80"], memory="512m", cpus=1.5,
                     command=["nginx", "-g", "daemon off;"])
    cmd = fake.calls[0]
    assert result["id"] == "abc123"
    assert "127.0.0.1:8080:80" in cmd
    assert "--privileged" not in cmd
    assert "--network=host" not in cmd
    assert json.loads((mgr.root / "web.json").read_text())["image"] == "nginx:alpine"


def test_container_rejects_public_bind_and_invalid_port(tmp_path, monkeypatch):
    mgr, _ = manager(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        mgr.run("web", "nginx", bind="0.0.0.0")
    with pytest.raises(ValueError):
        mgr.run("web", "nginx", ports=["70000:80"])


def test_container_volume_and_environment_validation(tmp_path, monkeypatch):
    mgr, _ = manager(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        mgr.run("web", "nginx", volumes=["/missing:/data:rw"])
    with pytest.raises(ValueError):
        mgr.run("web", "nginx", env=["BAD KEY=value"])


def test_list_inspect_logs_and_stop(tmp_path, monkeypatch):
    mgr, _ = manager(tmp_path, monkeypatch)
    assert mgr.list()[0]["name"] == "demo"
    assert mgr.inspect("web")["health"] == "healthy"
    assert mgr.logs("web").startswith("ok")
    assert mgr.stop("web") is True


def test_runtime_missing_is_clear(tmp_path, monkeypatch):
    monkeypatch.setattr("tdrive.containers.shutil.which", lambda name: None)
    mgr = ContainerManager(tmp_path)
    with pytest.raises(ContainerError, match="Docker or Podman"):
        mgr.list()
