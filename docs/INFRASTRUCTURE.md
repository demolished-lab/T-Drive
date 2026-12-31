# T-Drive infrastructure direction

## Current v1.0 boundary

T-Drive has two distinct planes:

- **Storage plane:** encrypted/chunked file assets in configured storage backends, including Telegram.
- **Compute plane:** processes run on a local machine or separately provisioned compute node.

The v1.0 local infrastructure layer adds static-site deployment and basic managed local process lifecycle. It is not a public cloud platform.

## Intended evolution

1. **Single-node private host:** static sites and explicitly registered local services, loopback-only by default.
2. **Secure application gateway:** TLS termination, identity/authentication, authorization, domain routing, secrets management and audit logs.
3. **Isolation and operations:** container/OS isolation, resource quotas, health checks, restart policy, logs, metrics and deployment rollback.
4. **Storage integration:** immutable release assets and large media/models fetched from T-Drive into local cache; databases remain on database-grade storage.
5. **Multi-node compute:** agents on trusted machines, capability discovery, workload placement, artifact distribution and node health.
6. **Production orchestration:** managed databases, backups, service discovery, DNS/domain integration, certificates, monitoring and disaster recovery.

## Workload placement principles

- Static assets and large immutable artifacts can be stored remotely and cached close to compute.
- Latency-sensitive databases should not be hosted as ordinary files in Telegram.
- AI inference and creative rendering execute on nodes with compatible CPU/GPU/RAM/storage.
- A service should be scheduled only when its required runtime, hardware, data and security policy are satisfied.
- Public exposure must be opt-in and should pass through a hardened gateway, never the development HTTP server.

## Current limitations

No public hosting, authentication, TLS, reverse proxy, container isolation, multi-node orchestration, remote deployment, database provisioning, automatic service recovery, or resource quotas are included in v1.0.
