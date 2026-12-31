<p align="center">
  <img src="docs/assets/brand/logo.svg" alt="T-Drive logo" width="120">
</p>

<p align="center">
  <img src="docs/assets/brand/hero.png" alt="T-Drive ? Telegram-backed virtual drive with honest local watchdog" width="100%">
</p>

<p align="center">
  <a href="#architecture">Architecture</a> ?
  <a href="#quick-start-windows">Quick start</a> ?
  <a href="#cli-reference">CLI</a> ?
  <a href="#security-model">Security</a> ?
  <a href="#limitations--support-matrix">Limitations</a> ?
  <a href="docs/brand-reference/BRAND_SYSTEM.md">Brand reference</a>
</p>

<p align="center">
  <img alt="Version" src="https://img.shields.io/badge/version-1.8.0-2563EB">
  <img alt="Python" src="https://img.shields.io/badge/python-%3E%3D3.11-0A1120">
  <img alt="License" src="https://img.shields.io/badge/license-Personal%20Use%20Only-b91c1c">
  <img alt="Tests" src="https://img.shields.io/badge/tests-90%20passed%20%2F%202%20skipped-16a34a">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%20(WinFsp)%20%7C%20Linux%2FmacOS%20(FUSE)-334155">
</p>

# T-Drive

T-Drive is a **hybrid personal storage and infrastructure operations platform**. It mounts encrypted remote storage as a normal virtual drive, and it also includes operator tools for compute nodes, constrained container workloads, routing, and guarded recovery/failover workflows.

It is intentionally documented as two connected planes:

| Plane | Responsibility | Current implementation |
|---|---|---|
| **Storage plane** | Store, retrieve, verify, and mount files | Telegram-backed chunked storage, AES-256-GCM encryption, manifests, cache, WinFsp/FUSE VFS, watchdog |
| **Operations plane** | Manage compute resources and workloads | Hardware/runtime discovery, authenticated node agent, static deploy, container lifecycle, routes, ops dashboard, placement, reconciliation, operator-triggered failover |

> **Honest scope:** T-Drive is not a fully managed cloud provider. Telegram is used as a storage backend (not compute). Public hosting, automatic self-healing, stateful replication, and unlimited/permanent storage are **not** claimed.

> **The 1 PB number is a virtual capacity display.** T-Drive can advertise `1.0 PB free of 1.0 PB` so the drive feels spacious, but the watchdog enforces real limits honestly: local disk headroom, cache eviction, upload pause/resume, FloodWait pacing, and optional remote quota caps.

## At-a-glance capabilities

### Storage and file management
- Telegram-backed storage backend (private channel on your own account).
- AES-256-GCM per-chunk authenticated encryption + SHA-256 verification.
- Chunked, resumable transfers; append-only manifests/revision history.
- Local verified chunk cache (LRU) and on-demand/range reads.
- Virtual filesystem mount (WinFsp on Windows, FUSE path on Linux/macOS).
- Duplicate detection (whole-file/chunk dedupe) and `verify` repair/rollback.
- Optional sequential streaming-upload mode for large new files.

### Reliability and resource management
- Observer watchdog (disk headroom, cache eviction, pause/resume, pacing).
- Adaptive chunk planning and Telegram FloodWait handling.
- Soft remote quota (`remote_quota_gb`) when configured.
- Persistent ops snapshots/reservations; node drain/uncordon.
- Workload reconciliation and guarded operator-triggered failover.

### Infrastructure operations
- Authenticated remote compute node agent (health/inventory + constrained endpoints).
- Static website deployment to a registered node.
- Constrained Docker/Podman workload management (local/remote).
- Local service health monitoring and opt-in guarded recovery.
- Domain-to-local-service route registry and Caddyfile generation.
- Resource-aware placement/dispatch for container-image workloads.

### Compute utilities
- CPU/RAM and NVIDIA GPU discovery (best-effort).
- `llama-server` / Ollama runtime detection.
- Advisory model memory-fit estimates.
- Model asset listing/preparation helpers and local runtime launch helpers.

## What can I actually do with T-Drive?

| Scenario | Workflow | Relevant components |
|---|---|---|
| Personal encrypted remote drive | Mount `T:` / a FUSE folder and use files normally | VFS, store, Telegram backend, cache |
| Large file storage/transfer | Upload/retrieve large files as verified chunks; resume after interruption | planner, store, retry/FloodWait, manifests |
| Encrypted asset backup (personal) | Store files encrypted before backend upload; keep recovery key offline | crypto, manifests, `export-key`/`import-key` |
| AI model library | Store model files and check local hardware/runtime fit | workloads, compute, `model-*` commands |
| Static website deployment | Register a node and deploy a static site archive/folder | nodes, infra, `node-deploy-static` |
| Constrained container workload | Run/inspect/stop an approved container workload | containers, nodes, orchestration |
| Maintenance window | Drain a node so no new workloads are scheduled | `node-drain` / `node-uncordon` |
| Guarded recovery | Trigger failover only after conservative offline observations | operations, orchestration, `ops-reconcile` / `ops-failover` |

## Architecture

The diagram is generated from AST import relationships (`scripts/generate_architecture.py`) and curated for readability. The core data path is: **Explorer/app -> WinFsp/FUSE adapter -> VFS -> chunk store/cache/crypto/db -> Telegram backend**. The watchdog observes local/queue/rate-limit state and controls pacing/pause behavior.

## Real screenshots

Real Windows evidence is stored in `docs/assets/screenshots/` (Explorer mount, GUI, and CLI captures) and `docs/assets/terminal/` (command output).

## Quick start (Windows)

### 1. Install
```powershell
git clone https://github.com/demolished-lab/T-Drive.git
cd T-Drive
python scripts/install.py
```
PowerShell alternative: `powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1`

The installer creates a local venv, installs dependencies, and can create a Desktop launcher. It does **not** ship Telegram credentials.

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

Keep the recovery key offline (`%LOCALAPPDATA%\T-Drive\T-Drive\recovery-key.txt` by default).

### 3. Use
Copy files into `T:` like a normal drive. Use `tdrive status` / `tdrive doctor` to inspect state.

## Linux/macOS (FUSE path)
```bash
python3 scripts/install.py
./scripts/start_tdrive.sh
```
The FUSE path exists in code; platform-specific validation is still recommended on the target machine.

## CLI reference

Full command names/flags: `python -m tdrive.cli --help`.

| Command family | Examples | Purpose |
|---|---|---|
| Storage/setup | `init`, `setup`, `mount`, `unmount`, `mount-workspace` | Configure/mount the drive |
| Sync/status | `sync`, `sync-upload`, `status`, `doctor`, `selftest` | Inspect and sync local state |
| Security/data | `export-key`, `import-key`, `verify`, `backup-metadata`, `prefetch` | Key handling and integrity/backup |
| Compute/models | `compute-info`, `runtime-list`, `model-check`, `model-list`, `model-prepare`, `llama-server` | Local hardware/runtime/model helpers |
| Streaming/services | `stream`, `service-create/start/stop`, `web-serve` | Local range streaming / local service helpers |
| Containers | `container-run/list/inspect/logs/stop` | Local Docker/Podman lifecycle |
| Nodes/deploy | `node-agent`, `node-add/list/check`, `node-deploy-static`, `node-container-*` | Authenticated remote node operations |
| Routes/control | `route-add/remove/list/check/caddyfile` | Local route registry + Caddyfile generation |
| Ops/orchestration | `ops-dashboard/watch/health/recover`, `ops-place/release`, `ops-dispatch/stop/reconcile/failover/workloads`, `node-drain/uncordon` | Guarded operations and workload control |

## Security model

- **Encryption:** chunks are encrypted with AES-256-GCM; manifests/chunks are verified (SHA-256 / authenticated decrypt).
- **Local secrets:** Telegram `api_id/api_hash`, session, SQLite DB, and encryption keys stay on your device. The app applies best-effort local file hardening.
- **Recovery key:** export/store it offline. Losing the key means encrypted data cannot be recovered.
- **Node agent:** bearer-token authenticated; use TLS for non-loopback access; do not expose publicly without hardening.
- **Remote execution boundary:** node/container endpoints are constrained; no arbitrary remote shell endpoint is provided.
- **Containers are third-party code:** review images, pin trusted digests, keep mounts minimal/read-only where possible.
- **Limitations:** no Windows DPAPI/explicit ACL key-vault integration is implemented; Telegram session files remain sensitive.

See `SECURITY.md` for reporting and handling guidance.

## Limitations & support matrix

| Area | Current status |
|---|---|
| Python | 3.11+ (project metadata) |
| Windows + WinFsp | Implemented; validated on Windows in this workspace (local selftest/tests) |
| Linux/macOS + FUSE | Implemented path exists; target-platform validation required |
| Telegram backend | Real-account dependent; rate limits/FloodWait/network apply |
| 1 PB capacity | Virtual display only; not Telegram quota |
| Public web hosting | Not built-in; Caddy/DNS/TLS/firewall are operator-managed |
| Automatic failover/self-healing | Not automatic; failover is operator-triggered and guarded |
| Stateful replication / exactly-once | Not implemented |
| Windows key protection | DPAPI/explicit ACL key protection not implemented |

Also see `docs/INFRASTRUCTURE.md` and `docs/limitations.md`.

## Verification & test evidence

Evidence from this workspace (date-stamped by local run context, not a universal guarantee):

- `.\.venv\Scripts\python.exe -m pytest -rs -q` -> **90 passed, 2 skipped, 0 failed** (Windows).
  - Skips: Linux FUSE mount test; Windows symlink privilege case.
- `scripts\validate_drive.py X:` -> **10/10 PASS** (local WinFsp selftest).
- Real Telegram smoke validation was previously run on Windows against a private channel with basic flows passing (throughput/network/account dependent).

Older archived build report (`BUILD_TEST_RESULTS.txt`) records v1.8.0 verification at 71 passed / 2 skipped in that environment; current repo test count is 90 passed / 2 skipped.

## Roadmap (honest)

**Available now:** encrypted chunked virtual drive, watchdog/rate-limit handling, verify/repair, local streaming, compute/model helpers, node/container/route/ops commands, guarded reconciliation/failover.

**Planned / not yet implemented:** key rotation, orphan chunk cleanup, transfer cancel/priority UI, stronger Windows key protection (DPAPI/ACL), broader platform validation, managed ingress/auth, richer telemetry, stateful replication/migration.

## Repository layout

```text
tdrive/                Core package (VFS, store, backends, observer, CLI, GUI, nodes/ops)
scripts/               Install/start/validation and asset generation scripts
docs/                  Infrastructure notes, limitations, and reference docs
docs/assets/           Brand assets, diagrams, screenshots, terminal captures
docs/brand-reference/  Supplied brand reference (logos/icons/tokens); unused screenshots trimmed
tests/                 Pytest suite
```

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e .[dev]
.\.venv\Scripts\python.exe -m pytest -rs -q
```

## License

**Personal Use Only.** This software is licensed for use on your own personal systems only. Redistribution, hosted/service use, third-party/commercial/organizational use, and publication of modified copies are not permitted without written permission. See [LICENSE](LICENSE).
