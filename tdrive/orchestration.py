"""T-Drive v1.7 workload dispatch, reconciliation and node maintenance.

Only container-image workloads are dispatched in this release. Arbitrary shell
commands, privileged containers, host networking and automatic live migration
are intentionally unsupported.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .infra import safe_name
from .nodes import NodeRegistry
from .operations import Operations


class Orchestrator:
    def __init__(self, workspace: str | Path, operations: Operations | None = None):
        self.workspace = Path(workspace).expanduser().resolve()
        self.ops = operations or Operations(self.workspace)
        self.registry = NodeRegistry(self.workspace)
        with self.ops._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS workload_runs (
              placement_id INTEGER PRIMARY KEY, container_name TEXT NOT NULL,
              image TEXT NOT NULL, ports TEXT NOT NULL, memory TEXT,
              cpus REAL, runtime TEXT NOT NULL DEFAULT 'container',
              state TEXT NOT NULL, container_id TEXT, detail TEXT NOT NULL DEFAULT '',
              updated_at REAL NOT NULL,
              FOREIGN KEY(placement_id) REFERENCES workload_placements(id));
            CREATE TABLE IF NOT EXISTS node_maintenance (
              node TEXT PRIMARY KEY, state TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
              updated_at REAL NOT NULL);
            """)

    def _node_is_drained(self, name: str) -> bool:
        with self.ops._db() as db:
            row = db.execute("SELECT state FROM node_maintenance WHERE node=?", (name,)).fetchone()
        return bool(row and row[0] == "DRAINED")

    def place_and_dispatch(self, name: str, image: str, *, cpu: float = 1,
                           memory_bytes: int = 0, gpu_memory_bytes: int = 0,
                           runtime: str | None = None, ports=(), memory: str | None = None,
                           cpus: float | None = None, timeout: float = 300) -> dict:
        name = safe_name(name)
        if not image or not isinstance(image, str) or len(image) > 512 or image.startswith("-") or "\0" in image:
            raise ValueError("A valid container image reference is required")
        ports = list(ports)
        if len(ports) > 32:
            raise ValueError("At most 32 port mappings are supported")
        nodes = self.ops.discover_nodes(timeout=min(max(timeout, 1), 10))
        nodes = {n: v for n, v in nodes.items() if not self._node_is_drained(n)}
        requirements = {"cpu": cpu, "memory_bytes": memory_bytes,
                        "gpu_memory_bytes": gpu_memory_bytes, "runtime": runtime}
        placement = self.ops.place_workload(name, requirements, nodes)
        if placement["state"] != "RESERVED":
            return placement
        placement_id, node = placement["id"], placement["node"]
        try:
            if node == "local":
                from .containers import ContainerManager
                result = ContainerManager(self.workspace).run(name, image, ports=ports,
                                                              memory=memory, cpus=cpus)
            else:
                result = self.registry.deploy_container(node, name, image, ports=ports,
                                                        memory=memory, cpus=cpus, timeout=timeout)
            container = result.get("container", result)
            with self.ops._db() as db:
                db.execute("INSERT OR REPLACE INTO workload_runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (placement_id, name, image, json.dumps(ports), memory, cpus,
                            "container", "RUNNING", container.get("id", ""), "", time.time()))
                db.execute("UPDATE workload_placements SET state='RUNNING' WHERE id=?", (placement_id,))
            self.ops._event("info", "dispatch", name, f"dispatched to {node}")
            return {**placement, "state": "RUNNING", "container": container}
        except Exception as exc:
            self.ops.release_placement(placement_id)
            with self.ops._db() as db:
                db.execute("UPDATE workload_placements SET state='FAILED' WHERE id=?", (placement_id,))
            self.ops._event("error", "dispatch_failed", name, str(exc))
            return {**placement, "state": "FAILED", "error": str(exc)}

    def stop(self, placement_id: int, *, remove: bool = False) -> dict:
        with self.ops._db() as db:
            row = db.execute("SELECT p.node,r.container_name FROM workload_placements p JOIN workload_runs r ON r.placement_id=p.id WHERE p.id=?", (int(placement_id),)).fetchone()
        if not row:
            raise KeyError(f"Unknown dispatched placement: {placement_id}")
        node, name = row[0], row[1]
        if node == "local":
            from .containers import ContainerManager
            stopped = ContainerManager(self.workspace).stop(name, remove=remove)
        else:
            stopped = self.registry.remote_container_stop(node, name, remove=remove).get("stopped", False)
        with self.ops._db() as db:
            db.execute("UPDATE workload_runs SET state=?,updated_at=? WHERE placement_id=?",
                       ("REMOVED" if remove else "STOPPED", time.time(), int(placement_id)))
            db.execute("UPDATE workload_placements SET state=? WHERE id=?",
                       ("REMOVED" if remove else "STOPPED", int(placement_id)))
        self.ops.release_placement(int(placement_id))
        return {"placement_id": int(placement_id), "stopped": bool(stopped), "removed": remove}

    def drain_node(self, node: str, *, reason: str = "operator requested") -> dict:
        node = safe_name(node)
        known = node == "local" or any(x["name"] == node for x in self.registry.list())
        if not known:
            raise KeyError(f"Unknown node: {node}")
        with self.ops._db() as db:
            db.execute("INSERT OR REPLACE INTO node_maintenance VALUES(?,?,?,?)",
                       (node, "DRAINED", reason[:1000], time.time()))
        self.ops._event("warning", "node_drained", node, reason)
        return {"node": node, "state": "DRAINED", "reason": reason}

    def uncordon_node(self, node: str) -> dict:
        node = safe_name(node)
        with self.ops._db() as db:
            db.execute("DELETE FROM node_maintenance WHERE node=?", (node,))
        self.ops._event("info", "node_uncordoned", node, "node returned to scheduler eligibility")
        return {"node": node, "state": "SCHEDULABLE"}

    def reconcile(self, timeout: float = 8) -> dict:
        """Refresh run states; do not blindly restart or migrate ambiguous workloads."""
        with self.ops._db() as db:
            rows = [dict(r) for r in db.execute("SELECT p.id,p.node,p.workload,r.container_name,r.image,r.state FROM workload_placements p JOIN workload_runs r ON r.placement_id=p.id WHERE r.state='RUNNING'")]
        outcomes = []
        for row in rows:
            try:
                if row["node"] == "local":
                    from .containers import ContainerManager
                    state = ContainerManager(self.workspace).inspect(row["container_name"])
                else:
                    state = self.registry.remote_container_inspect(row["node"], row["container_name"], timeout)
                running = bool(state.get("running")) if "running" in state else str(state.get("status", "")).lower() == "running"
                new_state = "RUNNING" if running else "STOPPED"
                detail = "container runtime inspection succeeded"
            except Exception as exc:
                new_state, detail = "UNKNOWN", str(exc)[:1000]
            with self.ops._db() as db:
                db.execute("UPDATE workload_runs SET state=?,detail=?,updated_at=? WHERE placement_id=?",
                           (new_state, detail, time.time(), row["id"]))
                db.execute("UPDATE workload_placements SET state=? WHERE id=?", (new_state, row["id"]))
            if new_state == "STOPPED":
                self.ops.release_placement(int(row["id"]))
                with self.ops._db() as db:
                    db.execute("UPDATE workload_placements SET state='STOPPED' WHERE id=?", (row["id"],))
            if new_state != "RUNNING":
                self.ops._event("warning", "workload_reconcile", row["workload"], detail)
            outcomes.append({"placement_id": row["id"], "node": row["node"], "state": new_state, "detail": detail})
        return {"checked": len(rows), "workloads": outcomes}


    def recover_failed_node_workload(self, placement_id: int, *, timeout: float = 8) -> dict:
        """Replace a workload only after two fresh probes confirm its remote node offline.

        The replacement is dispatched before the old reservation is released. The old
        container may be orphaned on a failed node and must be cleaned up if it returns.
        This is suitable only for workloads whose data/state is external or disposable.
        """
        if not 1 <= timeout <= 30:
            raise ValueError("timeout must be between 1 and 30 seconds")
        with self.ops._db() as db:
            row = db.execute("SELECT p.node,p.workload,p.requirements,r.container_name,r.image,r.ports,r.memory,r.cpus,r.state FROM workload_placements p JOIN workload_runs r ON r.placement_id=p.id WHERE p.id=?", (int(placement_id),)).fetchone()
        if not row:
            raise KeyError(f"Unknown dispatched placement: {placement_id}")
        node, workload, requirements, name, image, ports, memory, cpus, run_state = row
        if node == "local":
            return {"state": "blocked", "reason": "local-node failure cannot be independently verified", "placement_id": int(placement_id)}
        if run_state not in {"RUNNING", "UNKNOWN"}:
            return {"state": "blocked", "reason": f"workload state is {run_state}", "placement_id": int(placement_id)}
        observations = []
        for _ in range(2):
            snapshot = self.ops.discover_nodes(timeout=min(timeout, 10)).get(node, {})
            observations.append(snapshot.get("status", "UNKNOWN"))
        if observations != ["OFFLINE", "OFFLINE"]:
            return {"state": "blocked", "reason": "two consecutive fresh OFFLINE observations are required",
                    "placement_id": int(placement_id), "observations": observations}
        was_drained = self._node_is_drained(node)
        if not was_drained:
            self.drain_node(node, reason=f"temporary failover exclusion for placement {placement_id}")
        try:
            req = json.loads(requirements or "{}")
            replacement = self.place_and_dispatch(
                name, image, cpu=float(req.get("cpu", 1)),
                memory_bytes=int(req.get("memory_bytes", 0)),
                gpu_memory_bytes=int(req.get("gpu_memory_bytes", 0)),
                runtime=req.get("runtime"), ports=json.loads(ports or "[]"),
                memory=memory, cpus=cpus, timeout=timeout)
        finally:
            if not was_drained:
                self.uncordon_node(node)
        if replacement.get("state") != "RUNNING":
            return {"state": "failed", "reason": "replacement was not started; original placement retained",
                    "original_placement_id": int(placement_id), "replacement": replacement}
        self.ops.release_placement(int(placement_id))
        with self.ops._db() as db:
            db.execute("UPDATE workload_runs SET state='LOST',detail=?,updated_at=? WHERE placement_id=?",
                       ("node confirmed offline twice; replacement dispatched; old container may be orphaned", time.time(), int(placement_id)))
            db.execute("UPDATE workload_placements SET state='LOST' WHERE id=?", (int(placement_id),))
        self.ops._event("warning", "workload_failover", workload,
                        f"placement {placement_id} replaced by {replacement.get('id')} after two OFFLINE observations")
        return {"state": "RECOVERED", "original_placement_id": int(placement_id),
                "replacement": replacement, "old_node": node,
                "note": "The old container may remain on the failed node; clean it up if that node returns."}

    def status(self) -> dict:
        with self.ops._db() as db:
            runs = [dict(r) for r in db.execute("SELECT p.id,p.workload,p.node,p.state AS placement_state,r.container_name,r.image,r.state,r.detail,r.updated_at FROM workload_placements p JOIN workload_runs r ON r.placement_id=p.id ORDER BY p.id DESC LIMIT 200")]
            maintenance = [dict(r) for r in db.execute("SELECT * FROM node_maintenance ORDER BY node")]
        return {"runs": runs, "maintenance": maintenance}
