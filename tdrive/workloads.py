"""Large AI/model and creative-workload helpers for T-Drive.

T-Drive stores and stages assets; compute is delegated to local runtimes such as
llama.cpp. No model is executed from Telegram directly.
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Iterable

MODEL_ROOT = "AI/models/"
WORKSPACE_TEMPLATES = {
    "ai": ("models", "datasets", "embeddings", "outputs", "configs"),
    "video": ("footage", "audio", "graphics", "projects", "exports", "cache"),
    "audio": ("recordings", "samples", "sessions", "presets", "exports"),
    "3d": ("assets", "textures", "scenes", "renders", "exports"),
    "design": ("assets", "fonts", "references", "projects", "exports"),
    "development": ("src", "datasets", "build", "artifacts", "backups"),
}


def _safe_name(value: str) -> str:
    p = Path(value)
    if not value or p.is_absolute() or ".." in p.parts or "/" in value or "\\" in value:
        raise ValueError("Expected a safe relative name")
    return value


class WorkloadManager:
    def __init__(self, store, workspace: str | Path):
        self.store = store
        self.workspace = Path(workspace).expanduser().resolve()

    def models(self) -> list[dict]:
        out = []
        for path, manifest in sorted(self.store.current().items()):
            if path.startswith(MODEL_ROOT) and not path.endswith("/"):
                out.append({"name": path[len(MODEL_ROOT):], "path": path,
                            "size": manifest.get("size", 0), "sha256": manifest.get("sha256", ""),
                            "revision": manifest.get("rev", "")})
        return out

    def prepare_model(self, name: str, destination: str | Path | None = None) -> Path:
        name = _safe_name(name)
        path = MODEL_ROOT + name
        manifest = self.store.current().get(path)
        if not manifest:
            raise FileNotFoundError(f"Model is not in T-Drive: {name}")
        target = Path(destination) if destination else self.workspace / "models" / name
        target = target.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        return self.store.materialize(manifest, target)

    def create_workspace(self, kind: str, name: str) -> Path:
        if kind not in WORKSPACE_TEMPLATES:
            raise ValueError(f"Unknown workspace type: {kind}")
        name = _safe_name(name)
        root = (self.workspace / "creative" / kind / name).resolve()
        if self.workspace not in root.parents:
            raise ValueError("Workspace escapes configured root")
        for folder in WORKSPACE_TEMPLATES[kind]:
            (root / folder).mkdir(parents=True, exist_ok=True)
        metadata = {"tdrive_workspace": 1, "kind": kind, "name": name,
                    "folders": list(WORKSPACE_TEMPLATES[kind])}
        (root / ".tdrive-workspace.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return root

    @staticmethod
    def launch_llama_server(model: str | Path, executable: str = "llama-server",
                            host: str = "127.0.0.1", port: int = 8080,
                            context: int = 8192, gpu_layers: int = -1,
                            extra_args: Iterable[str] = ()) -> subprocess.Popen:
        model = Path(model).expanduser().resolve()
        if not model.is_file():
            raise FileNotFoundError(model)
        if not 1 <= int(port) <= 65535 or int(context) < 512:
            raise ValueError("Invalid server port or context size")
        command = [executable, "-m", str(model), "--host", host, "--port", str(port),
                   "-c", str(context), "-ngl", str(gpu_layers), *list(extra_args)]
        # No shell: paths and arguments are passed without shell interpretation.
        return subprocess.Popen(command, shell=False, stdin=subprocess.DEVNULL)

    @staticmethod
    def launch_ollama(model_tag: str, executable: str = "ollama") -> subprocess.Popen:
        if not model_tag or any(c in model_tag for c in "\r\n\0"):
            raise ValueError("Invalid Ollama model tag")
        return subprocess.Popen([executable, "run", model_tag], shell=False)
