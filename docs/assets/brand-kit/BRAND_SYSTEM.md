# T-Drive Brand Asset System (v1.8.0)

This asset kit establishes a cohesive, reusable, truthful visual identity for **T-Drive** extracted from the supplied reference direction and grounded directly in the verified `T-Drive v1.8.0` codebase.

## Design Direction & Tokens

| Token | Hex | Role |
|---|---|---|
| `--td-bg-void` | `#050A14` | Primary canvas / dark backdrop |
| `--td-bg-navy` | `#0A1120` | Section backgrounds & terminal chrome |
| `--td-bg-surface` | `#0F192D` | Cards, diagrams, elevated panels |
| `--td-border` | `#1F3154` | Crisp 1px structural framing |
| `--td-cyan` | `#00D4FF` | Primary accent, Storage Plane, active state |
| `--td-blue` | `#2563EB` | Secondary accent, Compute Plane, bevels |
| `--td-violet` | `#7C3AED` | Restrained highlight, Operations / Failover |
| `--td-text-primary` | `#F1F5F9` | Headlines & primary UI labels |
| `--td-text-secondary` | `#94A3B8` | Supporting copy & metadata |

Typography: **Space Grotesk** (display/wordmark), **Inter** (UI/body), **JetBrains Mono** (CLI, module paths, badges).

## Asset Inventory

1. **Logos (`logos/`)**
   - `tdrive-mark.svg` — Transparent-background geometric faceted **T** with orbital ring.
   - `tdrive-mark-monochrome.svg` — Light monochrome variant for dark backgrounds.
   - `tdrive-mark-dark.svg` — Dark monochrome variant for light surfaces.
   - `tdrive-wordmark.svg` — Standalone transparent **T-Drive** wordmark SVG.
   - `tdrive-lockup-horizontal.svg` & `tdrive-lockup-stacked.svg` — Reusable lockups.
2. **Favicon & App Icons (`icons/`)**
   - `favicon.svg`, `favicon.ico` (16/32/48), `app-icon-512.png`, `app-icon-192.png`, `apple-touch-icon.png`.
3. **Feature Icon Family (`icons/features/`)** — 12 consistent `24×24` stroke (`1.75px`) SVGs mapping strictly to implemented modules:
   - `storage-vfs.svg`, `encryption-aes.svg`, `observer-watchdog.svg`, `http-streaming.svg`
   - `compute-discovery.svg`, `container-runtime.svg`, `remote-nodes.svg`, `ingress-routes.svg`
   - `ops-health.svg`, `workload-orchestration.svg`, `operator-failover.svg`, `metadata-sqlite.svg`
4. **Banners (`banners/`)**
   - `readme-hero.svg` / `.png` / `.webp` (`1280×420`) — Truthful README hero with verified badges only (`v1.8.0`, `Python >=3.11`, `MIT`, `71 pass · 2 skip`).
   - `social-preview.svg` / `.png` / `.webp` (`1280×640`) — GitHub OpenGraph preview image.
5. **Verified Diagrams (`diagrams/`)**
   - `architecture.svg` / `.png` — Two-plane architecture derived from AST import analysis of all 34 modules in `tdrive/`.
   - `storage-write-pipeline.svg` / `.png` — Resumable chunked write & AES-256-GCM flow.
   - `workload-lifecycle.svg` / `.png` — v1.7–v1.8 placement, reconcile, drain, and 2× OFFLINE operator failover.
   - `module-dependency-graph.svg` — Layered L1–L4 module dependency map.
6. **Genuine CLI Captures (`screenshots/`)**
   - `cli-overview.png` — Real stdout of `tdrive compute-info` and `tdrive runtime-list`.
   - `cli-ops-dashboard.png` — Real stdout of `tdrive ops-dashboard`.
   - `cli-doctor.png` — Real stdout of `tdrive doctor`, `tdrive node-list`, and `tdrive route-list`.
   - `cli-demo.gif` — Optimized animated terminal GIF cycling those genuine CLI captures.

## Honest-Claims Policy & Product UI Note

- **Zero fabricated metrics**: All node counts (`3`), service counts (`12`), fake resource graphs (`98%`), and unverified compatibility claims from the concept reference were intentionally excluded.
- **Desktop GUI vs. Web Dashboard (`tdrive/gui.py`)**: Inspection of `tdrive/gui.py` confirms the existing UI is a **Tkinter desktop window** (`860×540`, tabs: `Transfers`, `Queue`, `History`; title bar still reads `T-Drive 0.6.0`), not a dark web dashboard. No fake web UI mockup was fabricated. To capture a native screenshot of `gui.py`, run `python run_gui.py` on Windows/desktop Python with `tkinter` installed and save the capture to `screenshots/gui-desktop.png`.
