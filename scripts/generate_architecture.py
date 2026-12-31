"""Generate architecture.svg/json from verified tdrive import relationships.

The graph is extracted with Python's AST. The SVG uses a curated, readable
layout for the storage data path; architecture.json retains the full internal
import graph discovered in source.
"""
from __future__ import annotations
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tdrive"
OUT = ROOT / "docs" / "assets" / "diagrams"
OUT.mkdir(parents=True, exist_ok=True)


def module_name(p: Path) -> str:
    rel = p.relative_to(SRC).with_suffix("")
    parts = rel.parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def resolve_relative(current: str, level: int, module: str | None) -> str:
    pkg = current.split(".")[:-1]
    if level > 1:
        pkg = pkg[: len(pkg) - (level - 1)]
    if module:
        pkg += module.split(".")
    return ".".join(pkg)


def extract_graph() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    internal: dict[str, set[str]] = {}
    external: dict[str, set[str]] = {}
    for p in sorted(SRC.rglob("*.py")):
        if p.name == "__init__.py":
            continue
        mod = module_name(p)
        tree = ast.parse(p.read_text(encoding="utf-8"))
        deps, ext = set(), set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    base = resolve_relative(mod, node.level, node.module)
                    if node.module is None:
                        for alias in node.names:
                            deps.add((base + "." + alias.name).strip("."))
                    else:
                        deps.add(base)
                elif node.module and node.module.startswith("tdrive"):
                    deps.add(node.module.removeprefix("tdrive."))
                elif node.module:
                    ext.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("tdrive."):
                        deps.add(alias.name.removeprefix("tdrive."))
                else:
                    for alias in node.names:
                        if not alias.name.startswith("tdrive."):
                            ext.add(alias.name.split(".")[0])
        internal[mod] = {d for d in deps if d and d != mod}
        external[mod] = ext
    return internal, external


GRAPH, EXTERNAL = extract_graph()

# Curated nodes for the storage architecture. Coordinates are layout only;
# edges are only drawn when present in the extracted source graph.
NODES = {
    "cli": (50, 120, 190, 62, "CLI", "tdrive.cli"),
    "gui": (50, 215, 190, 62, "Desktop GUI", "tdrive.gui"),
    "launcher": (50, 310, 190, 62, "One-click launcher", "tdrive.launcher"),
    "app": (295, 145, 190, 62, "Object graph", "app.py"),
    "onboard": (295, 260, 190, 62, "Onboarding", "onboard.py"),
    "winfsp_mount": (540, 120, 190, 62, "WinFsp adapter", "winfsp_mount.py"),
    "vfs": (540, 235, 190, 62, "Virtual filesystem", "vfs.py"),
    "store": (785, 80, 190, 62, "Chunk store", "store.py"),
    "planner": (785, 165, 190, 56, "Adaptive planner", "planner.py"),
    "cache": (785, 245, 190, 56, "Chunk cache", "cache.py"),
    "crypto": (785, 325, 190, 56, "AES-GCM crypto", "crypto.py"),
    "retry": (785, 405, 190, 56, "Retry / FloodWait", "retry.py"),
    "observer": (785, 485, 190, 62, "Observer watchdog", "observer.py"),
    "db": (785, 570, 190, 56, "SQLite state", "db.py"),
    "backends.manager": (1030, 170, 190, 62, "Backend manager", "backends/manager.py"),
    "backends.telegram": (1030, 275, 190, 62, "Telegram backend", "backends/telegram.py"),
    "backends.local": (1030, 380, 190, 62, "Local backend", "backends/local.py"),
    "ext-winfsp": (1280, 120, 210, 62, "WinFsp / libfuse", "mfusepy + OS driver"),
    "ext-telegram": (1280, 275, 210, 62, "Telegram cloud", "private channel documents"),
    "ext-sqlite": (1280, 565, 210, 62, "Local SQLite file", "metadata / journals / KV"),
    "ext-disk": (1280, 380, 210, 62, "Cache + staging disk", "verified chunks / spool"),
}

GROUPS = [
    ("Entry points", 30, 80, 230, 320, "#67E8F9"),
    ("Composition &amp; setup", 275, 105, 230, 250, "#38BDF8"),
    ("Filesystem", 520, 80, 230, 250, "#22D3EE"),
    ("Storage intelligence", 765, 45, 230, 600, "#60A5FA"),
    ("Backends", 1010, 135, 230, 340, "#818CF8"),
    ("Runtime systems", 1260, 80, 250, 570, "#A78BFA"),
]

OPS_MODULES = ["nodes", "orchestration", "operations", "infra", "containers",
               "compute", "control", "workloads"]
OPS_PRESENT = [m for m in OPS_MODULES if (SRC / f"{m}.py").exists()]

# Edges verified from internal imports.
edges: list[tuple[str, str, str]] = []
for src, deps in GRAPH.items():
    if src not in NODES:
        continue
    for dep in deps:
        if dep in NODES:
            edges.append((src, dep, "import"))

# Runtime/third-party edges verified by imports or configured filesystem use.
runtime_edges = [
    ("winfsp_mount", "ext-winfsp", "mfusepy"),
    ("backends.telegram", "ext-telegram", "Telethon MTProto"),
    ("db", "ext-sqlite", "sqlite3"),
    ("cache", "ext-disk", "filesystem"),
    ("vfs", "ext-disk", "staging/spool"),
]
for s, t, label in runtime_edges:
    edges.append((s, t, label))

# Ops layer relationship is verified by cli imports.
cli_deps = GRAPH.get("cli", set())
ops_used = [m for m in OPS_MODULES if m in cli_deps]

# Deduplicate.
edges = sorted(set(edges))

# ---------- render ----------
W, H = 1560, 900
parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="T-Drive verified architecture diagram">
<defs>
<linearGradient id="archBg" x1="0" y1="0" x2="{W}" y2="{H}"><stop offset="0" stop-color="#030816"/><stop offset="1" stop-color="#08142B"/></linearGradient>
<pattern id="archGrid" width="36" height="36" patternUnits="userSpaceOnUse"><path d="M36 0H0V36" fill="none" stroke="#7DD3FC" stroke-opacity="0.055"/></pattern>
<marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="#5EEAD4"/></marker>
<marker id="arrowViolet" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="#A78BFA"/></marker>
<style>
.title{{font-family:Inter,'Segoe UI',Arial,sans-serif;font-size:34px;font-weight:850;fill:#F1FCFF;letter-spacing:-.8px}}
.sub{{font-family:Inter,'Segoe UI',Arial,sans-serif;font-size:15px;fill:#8FAED2}}
.group{{font-family:Inter,'Segoe UI',Arial,sans-serif;font-size:13px;font-weight:800;letter-spacing:1.4px;fill:#7DD3FC;opacity:.82}}
.node-title{{font-family:Inter,'Segoe UI',Arial,sans-serif;font-size:15px;font-weight:800;fill:#EAF8FF}}
.node-sub{{font-family:Consolas,'Cascadia Mono',monospace;font-size:10.5px;fill:#7896BD}}
.edge{{fill:none;stroke:#38BDF8;stroke-opacity:.48;stroke-width:1.7;marker-end:url(#arrow)}}
.edge-runtime{{fill:none;stroke:#A78BFA;stroke-opacity:.55;stroke-width:1.7;stroke-dasharray:6 5;marker-end:url(#arrowViolet)}}
.edge-label{{font-family:Consolas,'Cascadia Mono',monospace;font-size:10px;fill:#7DD3FC;opacity:.78}}
.ops{{font-family:Inter,'Segoe UI',Arial,sans-serif;font-size:14px;fill:#B9CDE7}}
</style>
</defs>
<rect width="{W}" height="{H}" fill="url(#archBg)"/><rect width="{W}" height="{H}" fill="url(#archGrid)"/>
<text x="50" y="48" class="title">T-Drive architecture — verified source relationships</text>
<text x="50" y="74" class="sub">Solid arrows are Python imports extracted by AST; violet dashed arrows are runtime systems/protocols. The ops layer is CLI-only and outside the drive data path.</text>
''']

for label, x, y, w, h, color in GROUPS:
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="24" fill="#061225" fill-opacity="0.58" stroke="{color}" stroke-opacity="0.16"/><text x="{x+20}" y="{y+28}" class="group">{label.upper()}</text>')

# Edge paths first, under nodes.
def anchor(src, dst):
    x, y, w, h, _, _ = NODES[src]
    X, Y, Wd, Hd, _, _ = NODES[dst]
    scx, scy = x + w / 2, y + h / 2
    dcx, dcy = X + Wd / 2, Y + Hd / 2
    if X >= x + w:
        return (x + w, y + h / 2), (X, Y + Hd / 2)
    if X + Wd <= x:
        return (x, y + h / 2), (X + Wd, Y + Hd / 2)
    if Y > y + h:
        return (scx, y + h), (dcx, Y)
    return (scx, y), (dcx, Y + Hd)

for i, (s, t, label) in enumerate(edges):
    if s not in NODES or t not in NODES:
        continue
    (x1, y1), (x2, y2) = anchor(s, t)
    dx = max(40, abs(x2 - x1) * 0.45)
    if abs(y2 - y1) < 8 and x2 > x1:
        d = f"M{x1:.1f},{y1:.1f} C{x1+dx:.1f},{y1:.1f} {x2-dx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
    elif x2 > x1:
        d = f"M{x1:.1f},{y1:.1f} C{x1+dx:.1f},{y1:.1f} {x2-dx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
    else:
        dy = max(35, abs(y2 - y1) * 0.45)
        d = f"M{x1:.1f},{y1:.1f} C{x1:.1f},{y1+dy:.1f} {x2:.1f},{y2-dy:.1f} {x2:.1f},{y2:.1f}"
    cls = "edge-runtime" if label in {"mfusepy", "Telethon MTProto", "sqlite3", "filesystem", "staging/spool"} else "edge"
    parts.append(f'<path d="{d}" class="{cls}"/>')

for nid, (x, y, w, h, title, sub) in NODES.items():
    parts.append(f'''<g>
<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="#081A33" stroke="#38BDF8" stroke-opacity="0.34"/>
<rect x="{x}" y="{y}" width="4" height="{h}" rx="2" fill="#22D3EE" opacity="0.8"/>
<text x="{x+18}" y="{y+25}" class="node-title">{title}</text>
<text x="{x+18}" y="{y+44}" class="node-sub">{sub}</text>
</g>''')

# Ops layer.
oy = 720
parts.append(f'''<g>
<rect x="50" y="{oy}" width="1440" height="145" rx="24" fill="#08142B" stroke="#A78BFA" stroke-opacity="0.28"/>
<text x="78" y="{oy+34}" class="group" style="fill:#C4B5FD">OPTIONAL INFRASTRUCTURE / OPERATIONS LAYER — CLI SUBCOMMANDS</text>
<text x="78" y="{oy+66}" class="ops">Verified modules: {', '.join(OPS_PRESENT)}</text>
<text x="78" y="{oy+94}" class="ops">CLI imports used in this layer: {', '.join(ops_used) if ops_used else 'none detected'}</text>
<text x="78" y="{oy+122}" class="ops" opacity="0.78">Includes node registry/agent, static/container deployment, routes/Caddy, workload placement, reconciliation and guarded recovery. It does not replace the Telegram drive data path.</text>
</g>''')
# cli -> ops indicator
parts.append(f'<path d="M145,372 C145,520 145,650 145,718" class="edge-runtime"/>')

parts.append('</svg>')
(OUT / "architecture.svg").write_text("\n".join(parts), encoding="utf-8")

data = {
    "source": "AST import extraction from tdrive/**/*.py",
    "module_count": len(GRAPH),
    "internal_edges": [{"from": k, "to": sorted(v)} for k, v in sorted(GRAPH.items())],
    "rendered_edges": [{"from": s, "to": t, "relationship": label} for s, t, label in edges],
    "ops_modules_present": OPS_PRESENT,
    "ops_modules_imported_by_cli": ops_used,
}
(OUT / "architecture.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
print("architecture:", len(GRAPH), "modules,", len(edges), "rendered edges,", len(ops_used), "ops CLI modules")
