<p align="center">
  <img src="docs/assets/brand/logo.svg" alt="T-Drive logo" width="120">
</p>

<p align="center">
  <img src="docs/assets/brand/hero.png" alt="T-Drive — Telegram-backed virtual drive with honest local watchdog" width="100%">
</p>

<p align="center">
  <a href="docs/assets/diagrams/architecture.svg">Architecture</a> ·
  <a href="#quick-start-windows">Quick start</a> ·
  <a href="#validation">Validation</a> ·
  <a href="#security--limits">Security & limits</a> ·
  <a href="docs/brand-kit/BRAND_SYSTEM.md">Brand reference</a>
</p>

<p align="center">
  <img alt="Version" src="https://img.shields.io/badge/version-1.8.0-2563EB">
  <img alt="Python" src="https://img.shields.io/badge/python-%3E%3D3.11-0A1120">
  <img alt="License" src="https://img.shields.io/badge/license-Personal%20Use%20Only-b91c1c">
  <img alt="Tests" src="https://img.shields.io/badge/tests-90%20passed%20%2F%202%20skipped-16a34a">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%20(WinFsp)%20%7C%20Linux%2FmacOS%20(FUSE)-334155">
</p>

# T-Drive

T-Drive mounts a normal local drive letter/folder while storing file data as encrypted chunks in a backend you control. The default backend is Telegram (a private channel on your own account). Files are written through a local VFS, split into chunks, encrypted with AES-256-GCM, uploaded as documents, and fetched back on demand.

> **The 1 PB number is a virtual capacity display.** T-Drive can advertise `1.0 PB free of 1.0 PB` (Tele2Drive-style) so the drive feels spacious, but the watchdog enforces real limits honestly: local disk headroom, cache eviction, upload pause/resume, rate-limit pacing, and optional remote quota caps. Telegram has no public quota API and real account/anti-abuse limits still apply.

## What it is

- **Virtual drive, real files.** WinFsp/FUSE mount with normal file operations (`open/read/write/rename/delete/statfs`).
- **Encrypted chunk storage.** AES-256-GCM per chunk, SHA-256 verification, append-only manifests, rollback/repair via `tdrive verify`.
- **Telegram backend (default).** Uses your own Telegram app credentials and your own private channel. No distributor credentials are bundled.
- **Honest watchdog.** Samples disk/cache/queue/rate-limit state and pauses before unsafe local conditions; resumes when safe.
- **Transfer-aware.** Adaptive 2 GB/4 GB Telegram blob sizing by detected tier, bounded parallel transfers, FloodWait-aware retry, chunk/file dedupe, optional sequential streaming upload mode.
- **Local-first extras.** Desktop GUI, local HTTP range streaming, local compute/runtime helpers, and an experimental infra/ops layer (node agent, routes, container/workload commands) for advanced users.

## What it is not

- Not unlimited real storage. Telegram is a third-party backend with real limits and policies.
- Not a backup guarantee. Keep independent copies of important files.
- Not a hosted cloud product. The included node/container/ops commands are local/operator tools, not a managed platform.
- Not a claim that Telegram can execute models or run compute workloads. Model/runtime execution is local.

## Architecture

<p align="center">
  <img src="docs/assets/diagrams/architecture.png" alt="T-Drive verified architecture diagram" width="100%">
</p>

The diagram is generated from AST import relationships (`scripts/generate_architecture.py`) and curated for readability. The core data path is: **Explorer/app -> WinFsp/FUSE adapter -> VFS -> chunk store/cache/crypto/db -> Telegram backend**. The watchdog observes local/queue/rate-limit state and controls pacing/pause behavior.

## Real screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/assets/screenshots/explorer-t-drive.png" alt="T-Drive mounted as T: in Windows Explorer (real mount)" width="100%"><br><sub>Real mounted drive in Windows Explorer (WinFsp). File names shown are from actual test data.</sub></td>
    <td width="50%"><img src="docs/assets/screenshots/gui-desktop.png" alt="T-Drive desktop GUI (real Tkinter window)" width="100%"><br><sub>Real desktop GUI (<code>run_gui.py</code>, Tkinter). Basic transfer/queue/history view.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/assets/screenshots/cli-status.png" alt="Real tdrive status output" width="100%"><br><sub>Real <code>tdrive status</code> output captured on Windows.</sub></td>
    <td width="50%"><img src="docs/assets/screenshots/cli-doctor.png" alt="Real tdrive doctor output" width="100%"><br><sub>Real <code>tdrive doctor</code> output captured on Windows.</sub></td>
  </tr>
</table>
## Quick start (Windows)

### 1. Install
```powershell
git clone https://github.com/demolished-lab/T-Drive.git
cd T-Drive
python scripts/install.py
```
PowerShell alternative: `powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1`

The installer creates a local venv, installs dependencies, and creates a Desktop launcher. It does **not** install or share Telegram app credentials.

### 2. First run (one-time)
Run `T-Drive` from Desktop, or:
```powershell
scripts\start_tdrive.bat
```
First run will:
1. Check/install WinFsp (MSI download is SHA-256 verified before elevation).
2. Ask for **your own** Telegram `api_id`/`api_hash` from https://my.telegram.org/apps.
3. Sign in with your phone number + Telegram code.
4. Create a private Telegram storage channel and local encryption key.
5. Mount the drive (default `T:`).

Keep the recovery key offline (`%LOCALAPPDATA%\T-Drive\T-Drive\recovery-key.txt` by default). Losing the key means encrypted data cannot be recovered.

### 3. Use it
Copy files into `T:` like a normal drive. Use `tdrive status` / `tdrive doctor` to inspect state.

## Common commands

```powershell
.\.venv\Scripts\python.exe -m tdrive.cli setup
.\.venv\Scripts\python.exe -m tdrive.cli mount
.\.venv\Scripts\python.exe -m tdrive.cli status
.\.venv\Scripts\python.exe -m tdrive.cli doctor
.\.venv\Scripts\python.exe -m tdrive.cli verify
.\.venv\Scripts\python.exe -m tdrive.cli backup-metadata
```

Useful commands also include: `prefetch`, `selftest`, `pause/resume`, `export-key/import-key`, `stream`, `compute-info`, `model-list/model-prepare`, and the experimental `node-*` / `ops-*` / `route-*` commands.

## How it works

| Write path | Read path |
|---|---|
| <img src="docs/assets/diagrams/upload-workflow.png" alt="Upload workflow" width="100%"> | <img src="docs/assets/diagrams/read-workflow.png" alt="Read workflow" width="100%"> |

- **Chunking:** adaptive chunk planning (default 4/8/16 MiB planner; 2 GB/4 GB blob cap by tier).
- **Encryption:** per-chunk AES-256-GCM with AAD; keys stored locally.
- **Manifests:** append-only revisions in local SQLite; delete/rename publish new manifests.
- **Caching:** verified chunks cached locally; observer can evict unpinned cache under pressure.
- **Streaming upload mode:** optional (`streaming_upload: true`) sequential write optimization to reduce local staging for large new files.

## Validation

Evidence from this workspace (not a guarantee for every machine/account):

- Automated tests: `.\.venv\Scripts\python.exe -m pytest -rs -q` -> **90 passed, 2 skipped, 0 failed** (Windows run; skips were Linux FUSE / Windows symlink privilege cases).
- Local WinFsp drive selftest: `scripts\validate_drive.py X:` -> **10/10 PASS**.
- Real Telegram smoke validation was previously run on Windows against a private channel (`T-Drive Test`) with 1 PB virtual capacity reported and basic file/chunk/repair flows passing; observed throughput was network/account dependent (~150 KB/s in that run).
- Real CLI captures used in docs: `docs/assets/terminal/status.txt`, `docs/assets/terminal/doctor.txt`, `docs/assets/terminal/ops-dashboard.txt`.

Reproduce locally:
```powershell
.\.venv\Scripts\python.exe -m pytest -rs -q
.\.venv\Scripts\python.exe scripts\validate_drive.py X:
.\.venv\Scripts\python.exe -m tdrive.cli doctor
```

## Security & limits

- **Your credentials stay local.** Telegram `api_id/api_hash`, session, DB, and keys are stored on your device.
- **Protect local state.** Session/key files are sensitive. The app applies best-effort local file hardening; on Windows, also protect the user account/profile.
- **No fake durability claim.** Telegram channel storage is not a guaranteed permanent backup. Use `backup-metadata` and keep independent backups.
- **Rate limits are real.** FloodWait/backoff/pacing reduce failures but cannot remove Telegram limits.
- **Large writes need local space.** Streaming mode helps sequential writes, but local disk headroom is still required for cache/staging/SQLite/runtime.
- **Experimental ops layer.** Node/container/route/ops commands exist in code but should be treated as operator tooling; review security boundaries before exposing anything beyond loopback.

## Repository layout

```text
tdrive/                Core package (VFS, store, backends, observer, CLI, GUI, ops)
scripts/               Install/start/validation and asset generation scripts
docs/assets/           Brand assets, diagrams, real screenshots, terminal captures
docs/brand-reference/  Supplied brand reference (logos/icons/tokens); unused screenshots trimmed
tests/                 Pytest suite
```

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e .[dev]
.\.venv\Scripts\python.exe -m pytest -rs -q
```

Brand/diagram assets can be regenerated from source/captures:
```powershell
.\.venv\Scripts\python.exe scripts\generate_brand_assets.py
.\.venv\Scripts\python.exe scripts\generate_architecture.py
.\.venv\Scripts\python.exe scripts\render_brand_png.py
```

## License

**Personal Use Only.** This software is licensed for use on your own personal systems only. Redistribution, hosted/service use, third-party/commercial/organizational use, and publication of modified copies are not permitted without written permission. See [LICENSE](LICENSE).
