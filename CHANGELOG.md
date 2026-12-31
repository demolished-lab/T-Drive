# Changelog

## 1.8.0
- Added guarded operator-triggered failover after two fresh remote-node OFFLINE observations.
- Added temporary scheduler exclusion during failover and replacement-before-release ordering.
- Reconciliation now releases reservations for containers definitively observed stopped; UNKNOWN retains reservations.
- Documented stateless-workload requirement and orphan-container cleanup limitation.

## 1.7.0 ? Infrastructure workload orchestration
- Added constrained container workload dispatch to local or authenticated remote nodes after resource-aware placement.
- Added workload stop/remove operations with reservation release.
- Added workload reconciliation against container runtime state; ambiguous/offline state is reported as UNKNOWN.
- Added node drain/uncordon controls to exclude nodes from new workload placement.
- Added persistent workload run and node maintenance records plus CLI commands.
- Scope: container-image workloads only. No live migration, arbitrary remote commands, privileged mode, or automatic failover of stateful workloads.

## 1.6.0 ? Infrastructure operations layer
- Added persistent service health snapshots and HTTP endpoint probes.
- Added opt-in local service recovery policies with thresholds/windows/cooldowns/circuit limits.
- Added resource-aware workload placement and persistent CPU/RAM/GPU reservations.
- Added a unified JSON operations dashboard and CLI commands.
- Kept recovery limited to explicitly managed local services; no automatic remote/container restart.

## 1.5.0 ? Unified Cloud Control Center foundation
- Added persistent domain-to-local-service route registry with hostname and loopback-backend validation.
- Added backend health checks with status, latency, and failure reporting.
- Added Caddyfile generation for operator-managed reverse proxy and automatic HTTPS.
- Kept public ingress/cert issuance outside T-Drive process (Caddy/DNS/firewall remain operator-managed).

## 1.4.0 ? Remote container workload management
- Added authenticated remote Docker/Podman container deployment and lifecycle endpoints.
- Added controller commands to deploy, list, inspect, and stop remote containers.
- Restricted payloads to image, name, loopback port mappings, CPU/memory limits.
- Excluded remote shell commands, env injection, host volumes, privileged mode, host networking.

## 1.3.0 ? Remote static deployment
- Added authenticated static website deployment to registered compute nodes.
- Added archive-size/entry/expanded-size limits; rejects path traversal and symlink entries.
- Required `index.html`; staged/atomic deployment on destination node.
- Added `node-deploy-static` and configurable node-agent workspace.

## 1.2.0 ? Distributed node foundation
- Added authenticated read-only compute-node agent endpoints for health and hardware inventory.
- Added local node registry with environment-variable-based secret references.
- Required HTTPS/TLS for non-loopback node registration/agent listeners.
- Excluded remote shell execution and remote deployment from this release.
