# Limitations

This document states current limits plainly.

## Storage/backend
- The **1 PB** value is a virtual advertised capacity, not Telegram quota.
- Telegram is a third-party backend; FloodWait/rate limits, account limits, and policy changes apply.
- No public Telegram quota API is used; `remote_quota_gb` is a local soft cap.
- Telegram is not a guaranteed permanent backup. Keep independent backups.
- Deleted/replaced chunk blobs may remain orphaned (no full orphan GC).

## Filesystem/runtime
- Windows is the primary validated mount path (WinFsp). Linux/macOS FUSE path exists but needs platform validation.
- Large writes need local disk headroom (cache/staging/SQLite).
- Sequential streaming upload reduces staging for new sequential writes but is not a guarantee for all workloads.
- Empty folders and some filesystem semantics are limited by the VFS/backend model.

## Security
- No Windows DPAPI/explicit ACL key-vault integration is implemented.
- Session files and keys are sensitive local secrets.
- Node agent bearer token is administrative; do not expose without TLS/firewall.

## Infrastructure/ops
- No built-in public hosting stack (DNS/TLS/cert automation/firewall/reverse-proxy management are external).
- Container images are third-party executable code.
- No arbitrary remote shell endpoint by design.
- Failover is operator-triggered and guarded; no automatic self-healing.
- No stateful replication, exactly-once execution, or live migration.
