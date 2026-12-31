"""Safe, optional Docker/Podman container management for T-Drive.

Containers are local workloads. Published ports bind to loopback by default;
this module never enables privileged mode, host networking, or mounts the
container-engine socket. The engine CLI must be installed separately.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Sequence

from .infra import safe_name

_ENV_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ContainerError(RuntimeError):
    pass


class ContainerManager:
    def __init__(self, workspace: str | Path, runtime: str = "auto", runner=None):
        self.workspace = Path(workspace).expanduser().resolve()
        self.root = self.workspace / ".tdrive-infrastructure" / "containers"
        self.root.mkdir(parents=True, exist_ok=True)
        if runtime not in {"auto", "docker", "podman"}:
            raise ValueError("runtime must be auto, docker, or podman")
        self.requested_runtime = runtime
        self.runner = runner or subprocess.run

    def detect_runtime(self) -> str | None:
        choices = (self.requested_runtime,) if self.requested_runtime != "auto" else ("docker", "podman")
        for choice in choices:
            if shutil.which(choice):
                return choice
        return None

    def _runtime(self) -> str:
        value = self.detect_runtime()
        if not value:
            raise ContainerError("Docker or Podman CLI was not found. Install and start a container runtime first.")
        return value

    def _call(self, args: Sequence[str], *, check: bool = True, timeout: int = 60):
        cmd = [self._runtime(), *args]
        try:
            result = self.runner(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ContainerError(f"Container runtime command failed: {exc}") from exc
        if check and result.returncode:
            detail = (result.stderr or result.stdout or "no details").strip()
            raise ContainerError(f"{cmd[0]} command failed ({result.returncode}): {detail}")
        return result

    @staticmethod
    def _port(value: str) -> tuple[int, int]:
        try:
            host, target = (int(x) for x in value.split(":", 1))
        except (ValueError, TypeError):
            raise ValueError("Port must be HOST_PORT:CONTAINER_PORT")
        if not (1 <= host <= 65535 and 1 <= target <= 65535):
            raise ValueError("Ports must be between 1 and 65535")
        return host, target

    def run(self, name: str, image: str, *, ports: Sequence[str] = (),
            volumes: Sequence[str] = (), env: Sequence[str] = (),
            command: Sequence[str] = (), memory: str | None = None,
            cpus: float | None = None, bind: str = "127.0.0.1") -> dict:
        name = safe_name(name)
        if not image or "\0" in image or image.startswith("-"):
            raise ValueError("A valid container image is required")
        if bind not in {"127.0.0.1", "::1"}:
            raise ValueError("Container ports must bind to loopback in this release")
        args = ["run", "-d", "--name", name, "--restart", "unless-stopped"]
        for item in ports:
            host, target = self._port(item)
            args += ["-p", f"{bind}:{host}:{target}"]
        for item in volumes:
            parts = item.rsplit(":", 2)
            if len(parts) not in (2, 3):
                raise ValueError("Volume must be HOST_PATH:CONTAINER_PATH[:ro|rw]")
            host_path = Path(parts[0]).expanduser().resolve()
            container_path = parts[1]
            mode = parts[2] if len(parts) == 3 else "ro"
            if mode not in {"ro", "rw"} or not host_path.exists():
                raise ValueError("Volume source must exist and mode must be ro or rw")
            if not container_path.startswith("/") or ".." in Path(container_path).parts:
                raise ValueError("Container volume destination must be an absolute safe path")
            args += ["-v", f"{host_path}:{container_path}:{mode}"]
        for item in env:
            key, sep, value = item.partition("=")
            if not sep or not _ENV_KEY.fullmatch(key) or "\0" in value:
                raise ValueError(f"Invalid environment assignment: {item!r}")
            args += ["-e", item]
        if memory:
            if not re.fullmatch(r"[1-9][0-9]*(?:m|g|M|G)", memory):
                raise ValueError("Memory limit must look like 512m or 2g")
            args += ["--memory", memory]
        if cpus is not None:
            if not 0.1 <= float(cpus) <= 256:
                raise ValueError("CPU limit must be between 0.1 and 256")
            args += ["--cpus", str(float(cpus))]
        args.append(image)
        for part in command:
            if not isinstance(part, str) or "\0" in part:
                raise ValueError("Container command must be a string argument list")
        args.extend(command)
        result = self._call(args, timeout=300)
        container_id = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
        if not container_id:
            raise ContainerError("Container runtime returned no container ID")
        metadata = {"name": name, "id": container_id, "image": image,
                    "runtime": self._runtime(), "ports": list(ports), "bind": bind}
        (self.root / f"{name}.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return metadata

    def list(self) -> list[dict]:
        result = self._call(["ps", "-a", "--format", "{{json .}}"], check=True)
        rows = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                rows.append({"id": item.get("ID"), "name": item.get("Names"),
                             "image": item.get("Image"), "state": item.get("State"),
                             "status": item.get("Status"), "ports": item.get("Ports", "")})
            except json.JSONDecodeError:
                continue
        return rows

    def stop(self, name: str, *, remove: bool = False) -> bool:
        name = safe_name(name)
        result = self._call(["stop", "--time", "10", name], check=False, timeout=30)
        if result.returncode and "not running" not in (result.stderr or "").lower():
            # Docker/Podman may report an already-stopped container as an error.
            inspect = self._call(["inspect", name], check=False)
            if inspect.returncode:
                return False
        if remove:
            self._call(["rm", name], check=False)
            (self.root / f"{name}.json").unlink(missing_ok=True)
        return True

    def logs(self, name: str, tail: int = 200) -> str:
        safe_name(name)
        if not 1 <= int(tail) <= 10000:
            raise ValueError("tail must be between 1 and 10000")
        return self._call(["logs", "--tail", str(int(tail)), name], check=True).stdout

    def inspect(self, name: str) -> dict:
        safe_name(name)
        result = self._call(["inspect", name], check=True)
        data = json.loads(result.stdout)
        item = data[0] if isinstance(data, list) else data
        state = item.get("State", {})
        health = state.get("Health", {}).get("Status") if isinstance(state, dict) else None
        return {"name": name, "id": item.get("Id"), "status": state.get("Status"),
                "running": bool(state.get("Running")), "health": health,
                "restart_count": item.get("RestartCount", 0)}
