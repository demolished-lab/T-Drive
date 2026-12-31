## 1.8.0
- Added guarded operator-triggered failover after two fresh remote-node OFFLINE observations.
- Added temporary scheduler exclusion during failover and replacement-before-release ordering.
- Reconciliation now releases reservations for containers definitively observed stopped; UNKNOWN retains reservations.
- Documented stateless-workload requirement and orphan-container cleanup limitation.

# Changelog

## 1.6.0 — Infrastructure operations layer

- Added persistent service health snapshots and HTTP endpoint probes.
- Added opt-in local service recovery policies with consecutive-failure thresholds, restart windows, cooldowns, and circuit-breaker limits.
- Added resource-aware workload placement and persistent CPU/RAM/GPU reservations.
- Added a unified JSON operations dashboard and CLI commands.
- Kept recovery limited to explicitly managed local services; containers, databases, and remote node dispatch are not automatically restarted.
- Scheduler placement reserves capacity but does not execute or migrate workloads.


## 1.4.0 — Remote Container Workload Management
- Added authenticated remote Docker/Podman container deployment and lifecycle endpoints.
- Added controller commands to deploy, list, inspect, and stop remote containers.
- Restricted remote deployment payloads to image, name, loopback port mappings, CPU and memory limits.
- Explicitly excluded remote shell commands, environment injection, host volumes, privileged mode and host networking.
- Documented image trust, bearer-token protection, and the lack of public ingress/TLS automation.


## 1.3.0 — Remote Static Deployment
- Added authenticated deployment of static websites to registered compute nodes.
- Added archive-size, entry-count and expanded-size limits; rejects path traversal and symlink entries.
- Requires `index.html`; deployment uses the existing staged, atomic local deployment path on the remote node.
- Added `node-deploy-static` CLI command and configurable node-agent workspace.
- Remote service/container execution remains intentionally out of scope; no arbitrary remote command endpoint was added.

## 1.2.0 — Distributed Node Foundation
- Added authenticated, read-only compute-node agent endpoints for health and hardware inventory.
- Added a local node registry with environment-variable-based secret references.
- Required HTTPS for non-loopback node registration and TLS for non-loopback agent listeners.
- Deliberately excluded remote shell execution and remote deployment from this release.

## 1.5.0 — Unified Cloud Control Center foundation
- Added a persistent domain-to-local-service route registry with hostname and loopback-backend validation.
- Added backend health checks with status, latency, and failure reporting.
- Added Caddyfile generation for operator-managed reverse proxy and automatic HTTPS.
- Added route-add, route-list, route-remove, route-check, and route-caddyfile CLI commands.
- Kept public ingress and certificate issuance outside the T-Drive process: Caddy, DNS, and firewall configuration remain operator-managed.

## [1.7.0] - Infrastructure workload orchestration

- Added constrained container workload dispatch to local or authenticated remote nodes after resource-aware placement.
- Added workload stop/remove operations with reservation release.
- Added workload reconciliation against container runtime state; ambiguous/offline state is reported as UNKNOWN rather than triggering unsafe duplicate dispatch.
- Added node drain/uncordon controls to exclude nodes from new workload placement.
- Added persistent workload run and node maintenance records plus CLI commands.
- Scope: container-image workloads only. No live migration, arbitrary remote commands, privileged mode, or automatic failover of stateful workloads.
