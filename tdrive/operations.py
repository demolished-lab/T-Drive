"""T-Drive v1.8 infrastructure operations: health, guarded recovery and placement.

The operations layer is intentionally independent of the GUI. Its SQLite state is
persistent, local-only, and safe to run from a background process or CLI.
"""
from __future__ import annotations

import json
import math
import socket
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .compute import hardware_info
from .infra import Infrastructure, safe_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS service_health (
 name TEXT PRIMARY KEY, status TEXT NOT NULL, checked_at REAL NOT NULL,
 latency_ms REAL, detail TEXT NOT NULL DEFAULT '', failures INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS recovery_policies (
 name TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0, max_restarts INTEGER NOT NULL DEFAULT 3,
 window_seconds INTEGER NOT NULL DEFAULT 300, cooldown_seconds INTEGER NOT NULL DEFAULT 60,
 consecutive_failures INTEGER NOT NULL DEFAULT 2, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS recovery_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, action TEXT NOT NULL,
 outcome TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS node_telemetry (
 node TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL, checked_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS workload_placements (
 id INTEGER PRIMARY KEY AUTOINCREMENT, workload TEXT NOT NULL, node TEXT NOT NULL,
 requirements TEXT NOT NULL, state TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS resource_reservations (
 placement_id INTEGER PRIMARY KEY, cpu REAL NOT NULL, memory_bytes INTEGER NOT NULL,
 gpu_memory_bytes INTEGER NOT NULL, state TEXT NOT NULL,
 FOREIGN KEY(placement_id) REFERENCES workload_placements(id));
CREATE TABLE IF NOT EXISTS operational_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, severity TEXT NOT NULL, kind TEXT NOT NULL,
 subject TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_recovery_events_name_time ON recovery_events(name, created_at);
CREATE INDEX IF NOT EXISTS idx_placements_state ON workload_placements(state);
"""


class Operations:
    def __init__(self, workspace: str | Path, infra: Infrastructure | None = None):
        self.workspace = Path(workspace).expanduser().resolve()
        self.root = self.workspace / ".tdrive-infrastructure"
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "operations.sqlite3"
        self.infra = infra or Infrastructure(self.workspace)
        with self._db() as db:
            db.executescript(SCHEMA)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _event(self, severity: str, kind: str, subject: str, detail: str):
        with self._db() as db:
            db.execute("INSERT INTO operational_events(severity,kind,subject,detail,created_at) VALUES(?,?,?,?,?)",
                       (severity, kind, subject, detail[:4000], time.time()))

    @staticmethod
    def _probe(url: str, timeout: float) -> tuple[bool, float, str]:
        start = time.monotonic()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "T-Drive-Health/1.6"})
            with urllib.request.urlopen(req, timeout=timeout) as response:
                ok = 200 <= response.status < 400
                detail = f"HTTP {response.status}"
        except urllib.error.HTTPError as exc:
            ok, detail = False, f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            ok, detail = False, str(exc)[:500]
        return ok, (time.monotonic() - start) * 1000, detail

    def check_service(self, name: str, timeout: float = 2.0) -> dict:
        name = safe_name(name)
        if not 0.1 <= timeout <= 30:
            raise ValueError("timeout must be between 0.1 and 30 seconds")
        manifest = self.infra._read(name)
        if manifest.get("type") != "service":
            raise ValueError("Health monitoring currently supports managed services only")
        pid = self.infra._process(name)
        port = manifest.get("port")
        if not pid:
            status, latency, detail = "UNHEALTHY", None, "Managed process is not running"
        elif port:
            ok, latency, detail = self._probe(f"http://127.0.0.1:{int(port)}/", timeout)
            status = "HEALTHY" if ok else "UNHEALTHY"
        else:
            status, latency, detail = "HEALTHY", 0.0, "Process is running; no endpoint configured"
        with self._db() as db:
            previous = db.execute("SELECT failures FROM service_health WHERE name=?", (name,)).fetchone()
            failures = 0 if status == "HEALTHY" else (int(previous[0]) if previous else 0) + 1
            db.execute("INSERT OR REPLACE INTO service_health(name,status,checked_at,latency_ms,detail,failures) VALUES(?,?,?,?,?,?)",
                       (name, status, time.time(), latency, detail, failures))
        if status != "HEALTHY":
            self._event("warning", "service_health", name, detail)
        return {"name": name, "status": status, "pid": pid or None,
                "latency_ms": round(latency, 2) if latency is not None else None,
                "detail": detail, "consecutive_failures": failures}

    def check_all_services(self, timeout: float = 2.0) -> list[dict]:
        results = []
        for app in self.infra.list_apps():
            if app.get("type") == "service":
                results.append(self.check_service(app["name"], timeout))
        return results

    def set_recovery_policy(self, name: str, *, enabled: bool = False, max_restarts: int = 3,
                            window_seconds: int = 300, cooldown_seconds: int = 60,
                            consecutive_failures: int = 2) -> dict:
        name = safe_name(name)
        self.infra._read(name)
        if not 1 <= max_restarts <= 20 or not 30 <= window_seconds <= 86400:
            raise ValueError("max_restarts must be 1..20 and window_seconds 30..86400")
        if not 0 <= cooldown_seconds <= 86400 or not 1 <= consecutive_failures <= 20:
            raise ValueError("Invalid cooldown or consecutive_failures")
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO recovery_policies VALUES(?,?,?,?,?,?,?)",
                       (name, int(enabled), max_restarts, window_seconds, cooldown_seconds,
                        consecutive_failures, time.time()))
        self._event("info", "recovery_policy", name, json.dumps({"enabled": enabled,
            "max_restarts": max_restarts, "window_seconds": window_seconds,
            "cooldown_seconds": cooldown_seconds, "consecutive_failures": consecutive_failures}))
        return self.recovery_policy(name)

    def recovery_policy(self, name: str) -> dict:
        with self._db() as db:
            row = db.execute("SELECT * FROM recovery_policies WHERE name=?", (safe_name(name),)).fetchone()
        return dict(row) if row else {}

    def apply_recovery(self, name: str, *, force: bool = False) -> dict:
        """Evaluate and optionally execute a safe local service restart policy."""
        name = safe_name(name)
        policy = self.recovery_policy(name)
        if not policy or not policy["enabled"]:
            return {"name": name, "action": "none", "reason": "recovery policy disabled or absent"}
        health = self.check_service(name)
        if health["status"] == "HEALTHY":
            return {"name": name, "action": "none", "reason": "service healthy"}
        if not force and health["consecutive_failures"] < policy["consecutive_failures"]:
            return {"name": name, "action": "none", "reason": "failure threshold not reached"}
        now = time.time()
        with self._db() as db:
            rows = db.execute("SELECT created_at FROM recovery_events WHERE name=? AND action='restart' AND created_at>=? ORDER BY created_at DESC",
                              (name, now - policy["window_seconds"])).fetchall()
            last = db.execute("SELECT created_at FROM recovery_events WHERE name=? AND action='restart' ORDER BY created_at DESC LIMIT 1", (name,)).fetchone()
        if len(rows) >= policy["max_restarts"]:
            result = {"name": name, "action": "blocked", "reason": "restart limit reached; circuit breaker open"}
        elif last and now - last[0] < policy["cooldown_seconds"]:
            result = {"name": name, "action": "blocked", "reason": "recovery cooldown active"}
        else:
            # Managed process restart only; never attempt database/container recovery here.
            self.infra.stop_service(name)
            started = self.infra.start_service(name)
            result = {"name": name, "action": "restart", "result": started}
        with self._db() as db:
            db.execute("INSERT INTO recovery_events(name,action,outcome,detail,created_at) VALUES(?,?,?,?,?)",
                       (name, "restart", result["action"], json.dumps(result), now))
        self._event("warning" if result["action"] != "restart" else "info", "recovery", name, json.dumps(result))
        return result

    def record_node(self, name: str, payload: dict, status: str = "ONLINE") -> dict:
        name = safe_name(name)
        if status not in {"ONLINE", "DEGRADED", "OFFLINE", "UNKNOWN"}:
            raise ValueError("Invalid node status")
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO node_telemetry VALUES(?,?,?,?)",
                       (name, status, json.dumps(payload), time.time()))
        return {"name": name, "status": status, "telemetry": payload}

    @staticmethod
    def _capacity(node: dict) -> dict:
        info = node.get("hardware", node)
        ram = info.get("ram_available_bytes") or info.get("ram_free_bytes") or 0
        gpu = sum(int(g.get("memory_free_mib", 0)) * 1024**2 for g in info.get("gpus", []))
        return {"cpu": float(info.get("cpu_count", 1)), "memory_bytes": int(ram),
                "gpu_memory_bytes": gpu, "runtimes": info.get("runtimes", {})}

    def discover_nodes(self, timeout: float = 4.0) -> dict[str, dict]:
        """Collect a fresh local snapshot and best-effort authenticated remote snapshots."""
        local = hardware_info()
        nodes = {"local": {**local, "status": "ONLINE"}}
        self.record_node("local", local, "ONLINE")
        try:
            from .nodes import NodeRegistry
            registry = NodeRegistry(self.workspace)
            for entry in registry.list():
                name = entry["name"]
                try:
                    payload = registry.check(name, "info", timeout)
                    nodes[name] = {**payload, "status": "ONLINE"}
                    self.record_node(name, payload, "ONLINE")
                except Exception as exc:
                    nodes[name] = {"status": "OFFLINE", "error": str(exc)[:500]}
                    self.record_node(name, nodes[name], "OFFLINE")
        except Exception as exc:
            self._event("warning", "node_discovery", "registry", str(exc))
        return nodes

    def place_workload(self, workload: str, requirements: dict, nodes: dict[str, dict] | None = None) -> dict:
        """Choose and reserve a node. Does not dispatch or execute workload code."""
        if not workload or len(workload) > 128:
            raise ValueError("workload must be 1..128 characters")
        req = {"cpu": float(requirements.get("cpu", 1)),
               "memory_bytes": int(requirements.get("memory_bytes", 0)),
               "gpu_memory_bytes": int(requirements.get("gpu_memory_bytes", 0)),
               "runtime": requirements.get("runtime")}
        if not math.isfinite(req["cpu"]) or req["cpu"] <= 0 or min(req["memory_bytes"], req["gpu_memory_bytes"]) < 0:
            raise ValueError("Invalid workload resource requirements")
        if nodes is None:
            nodes = self.discover_nodes()
        candidates = []
        with self._db() as db:
            # Acquire the write lock before reading reservations so concurrent
            # schedulers cannot both observe the same free capacity.
            db.execute("BEGIN IMMEDIATE")
            for name, node in nodes.items():
                cap = self._capacity(node)
                status = node.get("status", "ONLINE")
                if status != "ONLINE": continue
                active = db.execute("SELECT COALESCE(SUM(cpu),0),COALESCE(SUM(memory_bytes),0),COALESCE(SUM(gpu_memory_bytes),0) FROM resource_reservations r JOIN workload_placements p ON p.id=r.placement_id WHERE p.node=? AND r.state='ACTIVE'", (name,)).fetchone()
                free_cpu = max(0.0, cap["cpu"] - float(active[0]))
                free_mem = max(0, cap["memory_bytes"] - int(active[1]))
                free_gpu = max(0, cap["gpu_memory_bytes"] - int(active[2]))
                runtime_ok = not req["runtime"] or bool(cap["runtimes"].get(req["runtime"]))
                if free_cpu >= req["cpu"] and free_mem >= req["memory_bytes"] and free_gpu >= req["gpu_memory_bytes"] and runtime_ok:
                    # Best fit: prefer lower remaining capacity after reservation to avoid stranding large nodes.
                    score = (free_cpu - req["cpu"]) + (free_mem - req["memory_bytes"]) / 2**30 + (free_gpu - req["gpu_memory_bytes"]) / 2**30
                    candidates.append((score, name, free_cpu, free_mem, free_gpu))
            if not candidates:
                return {"workload": workload, "state": "PENDING", "reason": "No online node satisfies resource and runtime requirements", "requirements": req}
            _, node_name, _, _, _ = min(candidates)
            cur = db.execute("INSERT INTO workload_placements(workload,node,requirements,state,created_at) VALUES(?,?,?,?,?)",
                             (workload, node_name, json.dumps(req), "RESERVED", time.time()))
            placement_id = cur.lastrowid
            db.execute("INSERT INTO resource_reservations VALUES(?,?,?,?,?)",
                       (placement_id, req["cpu"], req["memory_bytes"], req["gpu_memory_bytes"], "ACTIVE"))
        self._event("info", "placement", workload, f"reserved on {node_name}")
        return {"id": placement_id, "workload": workload, "node": node_name, "state": "RESERVED", "requirements": req}

    def release_placement(self, placement_id: int) -> bool:
        with self._db() as db:
            cur = db.execute("UPDATE resource_reservations SET state='RELEASED' WHERE placement_id=? AND state='ACTIVE'", (int(placement_id),))
            db.execute("UPDATE workload_placements SET state='RELEASED' WHERE id=?", (int(placement_id),))
            return cur.rowcount > 0

    def run_cycle(self, timeout: float = 2.0) -> dict:
        """Run one monitoring cycle and apply enabled service recovery policies."""
        health = self.check_all_services(timeout)
        recoveries = []
        for item in health:
            policy = self.recovery_policy(item["name"])
            if policy and policy["enabled"] and item["status"] != "HEALTHY":
                recoveries.append(self.apply_recovery(item["name"]))
        nodes = self.discover_nodes(timeout=max(timeout, 1.0))
        return {"checked_at": time.time(), "services": health, "recoveries": recoveries,
                "nodes": {name: node.get("status", "UNKNOWN") for name, node in nodes.items()}}

    def dashboard(self) -> dict:
        apps = self.infra.list_apps()
        with self._db() as db:
            health = [dict(r) for r in db.execute("SELECT * FROM service_health ORDER BY name")]
            policies = [dict(r) for r in db.execute("SELECT * FROM recovery_policies ORDER BY name")]
            placements = [dict(r) for r in db.execute("SELECT * FROM workload_placements ORDER BY id DESC LIMIT 100")]
            nodes = [dict(r) for r in db.execute("SELECT * FROM node_telemetry ORDER BY node")]
            events = [dict(r) for r in db.execute("SELECT * FROM operational_events ORDER BY id DESC LIMIT 100")]
        local = hardware_info()
        return {"version": "1.8.0", "generated_at": time.time(), "local_resources": local,
                "summary": {"apps": len(apps), "services_running": sum(bool(a.get("running")) for a in apps if a.get("type") == "service"),
                            "services_unhealthy": sum(h["status"] == "UNHEALTHY" for h in health),
                            "nodes_online": sum(n["status"] == "ONLINE" for n in nodes),
                            "active_reservations": sum(p["state"] == "RESERVED" for p in placements)},
                "apps": apps, "health": health, "policies": policies,
                "nodes": [{**n, "payload": json.loads(n["payload"])} for n in nodes],
                "placements": [{**p, "requirements": json.loads(p["requirements"])} for p in placements],
                "events": events}
