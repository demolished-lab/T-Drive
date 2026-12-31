# Roadmap

This roadmap is intentionally conservative. Items move only when implemented and verified.

## Available (current)
- Encrypted chunked Telegram-backed virtual drive (WinFsp/FUSE path).
- Watchdog for local headroom/rate-limit pacing and honest status.
- Manifest verification/repair, dedupe, local cache, range streaming.
- Local compute/model helper commands.
- Authenticated node agent, static deploy, constrained container workflows.
- Route registry/Caddyfile generation, ops dashboard, placement/reconciliation.
- Guarded operator-triggered failover.

## Planned
- Key rotation and stronger Windows key protection (DPAPI/explicit ACL integration).
- Orphaned chunk cleanup and transfer cancel/priority controls.
- Better offline pinning/restore UX.
- Broader Linux/macOS validation evidence.
- Stronger public-ingress/auth story (operator-managed, documented).
- Richer telemetry and safer stateful workload handling.

## Not claimed
- Automatic self-healing production orchestration.
- Unlimited/permanent Telegram storage.
- Exactly-once/stateful failover or data replication.
