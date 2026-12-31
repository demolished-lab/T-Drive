"""Render selected SVG assets to PNG with headless Microsoft Edge.

SVG remains the source of truth; PNGs are generated for GitHub social preview,
README compatibility and raster icon conversion.
"""
from __future__ import annotations
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
EDGE = next((p for p in EDGE_CANDIDATES if Path(p).exists()), None)

TARGETS = [
    ROOT / "docs/assets/brand/hero.svg",
    ROOT / "docs/assets/brand/social-card.svg",
    ROOT / "docs/assets/brand/t-drive-icon.svg",
    ROOT / "docs/assets/diagrams/architecture.svg",
    ROOT / "docs/assets/diagrams/upload-workflow.svg",
    ROOT / "docs/assets/diagrams/read-workflow.svg",
    ROOT / "docs/assets/diagrams/watchdog-workflow.svg",
    ROOT / "docs/assets/diagrams/onboarding-workflow.svg",
    ROOT / "docs/assets/icons/icon-family-preview.svg",
]


def svg_size(path: Path) -> tuple[int, int]:
    text = path.read_text(encoding="utf-8")[:1000]
    w = int(float(re.search(r'width="([\d.]+)', text).group(1)))
    h = int(float(re.search(r'height="([\d.]+)', text).group(1)))
    return w, h


def render(svg: Path, out: Path, width: int | None = None, height: int | None = None):
    if not EDGE:
        raise SystemExit("Microsoft Edge was not found; cannot rasterize SVG.")
    w, h = svg_size(svg)
    w, h = width or w, height or h
    profile = ROOT / ".edge-brand-profile"
    url = svg.resolve().as_uri()
    cmd = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
           f"--user-data-dir={profile}", f"--window-size={w},{h}",
           f"--screenshot={out}", url]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if not out.exists() or out.stat().st_size < 1000:
        print(p.stdout[-1000:], p.stderr[-1000:])
        raise RuntimeError(f"render failed: {svg}")
    print("rendered", out.relative_to(ROOT), out.stat().st_size)


def main():
    for svg in TARGETS:
        out = svg.with_suffix(".png")
        if svg.name == "social-card.svg":
            out = svg.parent / "t-drive-social-preview.png"
        if svg.name == "t-drive-icon.svg":
            out = svg.parent / "t-drive-icon-512.png"
        render(svg, out)

if __name__ == "__main__":
    main()
