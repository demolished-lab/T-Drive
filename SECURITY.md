# Security Policy

## Scope
T-Drive handles sensitive local material (Telegram API credentials, Telegram session files, encryption keys/recovery keys, local SQLite metadata) and can control local/remote workloads.

## Reporting
If you find a security issue, do **not** post secrets, session files, recovery keys, tokens, or private channel data in a public issue.

- Prefer a private report to the repository owner/maintainers.
- Include: affected version/commit, OS, reproduction steps, impact, and logs with secrets redacted.

## Security-sensitive areas
- `tdrive/crypto.py`, `tdrive/store.py` (encryption/manifests/verification)
- `tdrive/onboard.py`, `tdrive/defaults.py` (setup, key/session handling, installer verification)
- `tdrive/nodes.py`, `tdrive/cli.py` (node agent auth/TLS boundaries)
- `tdrive/containers.py`, `tdrive/orchestration.py` (container/runtime controls)

## Operational guidance
- Use your own Telegram credentials; keep session/key files local.
- Back up recovery keys offline; losing keys means encrypted data is unrecoverable.
- Do not expose node-agent or local services to the public Internet without TLS, auth, firewalling, and review.
- Treat container images as third-party executable code.
- Telegram is not a guaranteed permanent backup; keep independent backups.
