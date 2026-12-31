"""Local compute discovery and conservative model-fit estimates.

This module never downloads or executes code. It reports host capabilities and
estimates whether a local model file is likely to fit in available memory.
"""
from __future__ import annotations
import os
import platform
import shutil
import subprocess
from pathlib import Path


def _ram_bytes() -> int | None:
    try:
        import psutil  # optional
        return int(psutil.virtual_memory().total)
    except Exception:
        pass
    if hasattr(os, "sysconf"):
        try:
            return int(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
        except (ValueError, OSError, TypeError):
            pass
    return None


def _nvidia_gpus() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        result = subprocess.run(
            [exe, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=True,
        )
        devices = []
        for line in result.stdout.splitlines():
            fields = [part.strip() for part in line.split(",", 2)]
            if len(fields) == 3:
                devices.append({"name": fields[0], "memory_total_mib": int(fields[1]),
                                "memory_free_mib": int(fields[2]), "source": "nvidia-smi"})
        return devices
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def hardware_info() -> dict:
    ram = _ram_bytes()
    try:
        import psutil
        free_ram = int(psutil.virtual_memory().available)
    except Exception:
        free_ram = None
    gpus = _nvidia_gpus()
    return {
        "system": platform.system(), "release": platform.release(),
        "machine": platform.machine(), "cpu_count": os.cpu_count() or 1,
        "ram_total_bytes": ram, "ram_available_bytes": free_ram,
        "gpus": gpus,
        "runtimes": {"llama-server": shutil.which("llama-server"),
                     "ollama": shutil.which("ollama")},
        "notes": ["GPU discovery currently supports NVIDIA via nvidia-smi.",
                  "RAM estimates are advisory; actual fit depends on quantization, context, runtime and other workloads."],
    }


def model_fit(model: str | Path, context: int = 8192, reserve_gib: float = 2.0) -> dict:
    path = Path(model).expanduser()
    if not path.is_file():
        raise FileNotFoundError(path)
    if context < 512 or context > 2_000_000:
        raise ValueError("Context must be between 512 and 2,000,000 tokens")
    if reserve_gib < 0 or reserve_gib > 1024:
        raise ValueError("Invalid memory reserve")
    info = hardware_info()
    size = path.stat().st_size
    # Conservative heuristic: resident weights plus 15% runtime overhead and
    # a context-dependent KV allowance. This is not a model-format parser.
    weights = int(size * 1.15)
    kv = max(512 * 1024**2, int((context / 4096) * min(size * 0.08, 8 * 1024**3)))
    required = weights + kv + int(reserve_gib * 1024**3)
    available = info["ram_available_bytes"] or info["ram_total_bytes"]
    gpu_free = sum(g["memory_free_mib"] for g in info["gpus"]) * 1024**2
    usable = (available or 0) + gpu_free
    fits = None if not usable else usable >= required
    return {"model": str(path.resolve()), "model_size_bytes": size,
            "context_tokens": context, "estimated_weights_bytes": weights,
            "estimated_kv_cache_bytes": kv, "reserve_bytes": int(reserve_gib * 1024**3),
            "estimated_required_bytes": required, "host_ram_available_bytes": available,
            "detected_nvidia_vram_free_bytes": gpu_free,
            "likely_to_fit": fits,
            "warning": "Advisory estimate only. GPU offload, runtime allocation and model architecture can materially change memory use."}


def runtime_info() -> list[dict]:
    result = []
    for name in ("llama-server", "ollama"):
        path = shutil.which(name)
        result.append({"name": name, "available": bool(path), "executable": path})
    return result
