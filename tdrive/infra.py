"""Local application and website hosting primitives for T-Drive.

T-Drive stores and stages assets; this module runs workloads on the local
compute node. It deliberately defaults all HTTP listeners to loopback.
"""
from __future__ import annotations
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Sequence
from urllib.parse import unquote, urlsplit

_SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")


def safe_name(value: str) -> str:
    if not value or value in {".", ".."} or any(c not in _SAFE for c in value):
        raise ValueError("Name must contain only letters, numbers, dot, underscore or hyphen")
    return value


class Infrastructure:
    def __init__(self, workspace: str | Path):
        self.workspace = Path(workspace).expanduser().resolve()
        self.root = self.workspace / ".tdrive-infrastructure"
        self.apps = self.root / "apps"
        self.state = self.root / "state"
        self.apps.mkdir(parents=True, exist_ok=True)
        self.state.mkdir(parents=True, exist_ok=True)

    def app_dir(self, name: str) -> Path:
        return self.apps / safe_name(name)

    def _manifest_path(self, name: str) -> Path:
        return self.app_dir(name) / "tdrive-app.json"

    def _read(self, name: str) -> dict:
        p = self._manifest_path(name)
        if not p.is_file():
            raise FileNotFoundError(f"Unknown T-Drive application: {name}")
        return json.loads(p.read_text(encoding="utf-8"))

    def deploy_static(self, source: str | Path, name: str) -> Path:
        name = safe_name(name)
        src = Path(source).expanduser().resolve()
        if not src.is_dir():
            raise NotADirectoryError(src)
        if any(p.is_symlink() for p in src.rglob("*")):
            raise ValueError("Static deployment refuses symbolic links")
        target = self.app_dir(name)
        stage = self.apps / f".{name}.stage-{os.getpid()}"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        try:
            shutil.copytree(src, stage / "public", dirs_exist_ok=True)
            (stage / "tdrive-app.json").write_text(json.dumps({
                "schema": 1, "name": name, "type": "static", "created": time.time(),
                "public_dir": "public"
            }, indent=2), encoding="utf-8")
            if target.exists():
                backup = self.apps / f".{name}.previous"
                if backup.exists(): shutil.rmtree(backup)
                target.replace(backup)
                try: stage.replace(target)
                except Exception:
                    backup.replace(target)
                    raise
                shutil.rmtree(backup, ignore_errors=True)
            else:
                stage.replace(target)
        finally:
            if stage.exists(): shutil.rmtree(stage, ignore_errors=True)
        return target

    def create_service(self, name: str, command: Sequence[str], cwd: str = ".", port: int | None = None) -> Path:
        name = safe_name(name)
        if not command or not all(isinstance(x, str) and x and "\0" not in x for x in command):
            raise ValueError("command must be a non-empty argument array")
        if port is not None and not 1 <= int(port) <= 65535:
            raise ValueError("port must be between 1 and 65535")
        app = self.app_dir(name)
        app.mkdir(parents=True, exist_ok=True)
        work = (app / cwd).resolve()
        if work != app and app not in work.parents:
            raise ValueError("Service working directory must stay inside its application directory")
        work.mkdir(parents=True, exist_ok=True)
        manifest = {"schema": 1, "name": name, "type": "service", "created": time.time(),
                    "command": list(command), "cwd": str(work.relative_to(app)), "port": port}
        self._manifest_path(name).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return app

    def _pid_path(self, name: str) -> Path:
        return self.state / f"{safe_name(name)}.pid"

    def _process(self, name: str) -> int:
        try: pid = int(self._pid_path(name).read_text().strip())
        except (OSError, ValueError): return 0
        try:
            os.kill(pid, 0)
            return pid
        except (OSError, ProcessLookupError):
            self._pid_path(name).unlink(missing_ok=True)
            return 0

    def start_service(self, name: str) -> dict:
        m = self._read(name)
        if m.get("type") != "service":
            raise ValueError("Only service deployments can be started as managed processes")
        existing = self._process(name)
        if existing: return {"name": name, "pid": existing, "already_running": True}
        app = self.app_dir(name)
        cwd = (app / m.get("cwd", ".")).resolve()
        if cwd != app and app not in cwd.parents: raise ValueError("Invalid service working directory")
        log_path = self.state / f"{safe_name(name)}.log"
        log = open(log_path, "ab")
        try:
            proc = subprocess.Popen(m["command"], cwd=cwd, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, shell=False,
                                    close_fds=(os.name != "nt"))
        finally:
            log.close()
        self._pid_path(name).write_text(str(proc.pid), encoding="ascii")
        return {"name": name, "pid": proc.pid, "port": m.get("port"), "log": str(log_path)}

    def stop_service(self, name: str, timeout: float = 8.0) -> bool:
        pid = self._process(name)
        if not pid: return False
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T"], capture_output=True, timeout=5)
            else:
                os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if os.name != "nt":
                    try:
                        waited, _ = os.waitpid(pid, os.WNOHANG)
                        if waited == pid: break
                    except ChildProcessError:
                        pass
                try: os.kill(pid, 0)
                except OSError: break
                time.sleep(0.1)
            else:
                if os.name == "nt": subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
                else:
                    try: os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                    try: os.waitpid(pid, 0)
                    except ChildProcessError: pass
        finally:
            self._pid_path(name).unlink(missing_ok=True)
        return True

    def list_apps(self) -> list[dict]:
        result = []
        for p in sorted(self.apps.iterdir()):
            if not p.is_dir() or p.name.startswith(".") or not (p / "tdrive-app.json").is_file(): continue
            try:
                m = json.loads((p / "tdrive-app.json").read_text(encoding="utf-8"))
                result.append({"name": m.get("name", p.name), "type": m.get("type"),
                               "running": bool(self._process(p.name)), "port": m.get("port")})
            except (OSError, ValueError):
                result.append({"name": p.name, "type": "invalid", "running": False})
        return result

    def serve_static(self, name: str, host: str = "127.0.0.1", port: int = 8787) -> ThreadingHTTPServer:
        m = self._read(name)
        if m.get("type") != "static": raise ValueError("Application is not a static website")
        if not 0 <= int(port) <= 65535: raise ValueError("Invalid port")
        root = (self.app_dir(name) / m["public_dir"]).resolve()
        if root != self.app_dir(name) and self.app_dir(name) not in root.parents:
            raise ValueError("Invalid public directory")
        if not root.is_dir(): raise FileNotFoundError(root)
        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs): super().__init__(*args, directory=str(root), **kwargs)
            def translate_path(self, path):
                # Resolve URL paths under the deployment root; reject traversal.
                clean = unquote(urlsplit(path).path).lstrip("/")
                candidate = (root / clean).resolve()
                if candidate != root and root not in candidate.parents: return str(root / "__not_found__")
                if candidate.is_dir() and not (candidate / "index.html").exists():
                    return str(root / "__not_found__")
                return str(candidate)
            def log_message(self, fmt, *args): pass
        return ThreadingHTTPServer((host, int(port)), Handler)
