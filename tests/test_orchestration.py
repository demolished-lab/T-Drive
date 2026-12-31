import json
import pytest
from tdrive.orchestration import Orchestrator


def test_node_drain_and_uncordon(tmp_path):
    orch = Orchestrator(tmp_path)
    # Local node is always a known node.
    assert orch.drain_node("local")["state"] == "DRAINED"
    assert orch._node_is_drained("local")
    assert orch.uncordon_node("local")["state"] == "SCHEDULABLE"
    assert not orch._node_is_drained("local")


def test_unknown_node_cannot_be_drained(tmp_path):
    orch = Orchestrator(tmp_path)
    with pytest.raises(KeyError):
        orch.drain_node("missing-node")


def test_dispatch_rejects_invalid_image_before_placement(tmp_path):
    orch = Orchestrator(tmp_path)
    with pytest.raises(ValueError):
        orch.place_and_dispatch("demo", "--privileged")


def test_empty_reconcile_and_status(tmp_path):
    orch = Orchestrator(tmp_path)
    assert orch.reconcile() == {"checked": 0, "workloads": []}
    assert orch.status() == {"runs": [], "maintenance": []}


def test_placement_failure_is_returned_not_hidden(tmp_path, monkeypatch):
    orch = Orchestrator(tmp_path)
    monkeypatch.setattr(orch.ops, "discover_nodes", lambda timeout=4: {})
    result = orch.place_and_dispatch("demo", "alpine:latest")
    assert result["state"] == "PENDING"
    assert "No online node" in result["reason"]


def test_reconcile_releases_reservation_when_container_is_stopped(tmp_path, monkeypatch):
    orch = Orchestrator(tmp_path)
    # A synthetic placement/run pair exercises the stale-reservation cleanup path.
    with orch.ops._db() as db:
        cur = db.execute("INSERT INTO workload_placements(workload,node,requirements,state,created_at) VALUES(?,?,?,?,?)",
                         ("demo", "local", '{"cpu":1}', "RUNNING", 1.0))
        pid = cur.lastrowid
        db.execute("INSERT INTO resource_reservations VALUES(?,?,?,?,?)", (pid, 1, 0, 0, "ACTIVE"))
        db.execute("INSERT INTO workload_runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (pid, "demo", "alpine", "[]", None, None, "container", "RUNNING", "x", "", 1.0))
    class FakeManager:
        def __init__(self, workspace): pass
        def inspect(self, name): return {"running": False, "status": "exited"}
    monkeypatch.setattr("tdrive.containers.ContainerManager", FakeManager)
    result = orch.reconcile()
    assert result["workloads"][0]["state"] == "STOPPED"
    with orch.ops._db() as db:
        assert db.execute("SELECT state FROM resource_reservations WHERE placement_id=?", (pid,)).fetchone()[0] == "RELEASED"
        assert db.execute("SELECT state FROM workload_placements WHERE id=?", (pid,)).fetchone()[0] == "STOPPED"


def test_failover_requires_two_offline_observations(tmp_path, monkeypatch):
    orch = Orchestrator(tmp_path)
    with orch.ops._db() as db:
        cur = db.execute("INSERT INTO workload_placements(workload,node,requirements,state,created_at) VALUES(?,?,?,?,?)",
                         ("demo", "worker", '{"cpu":1}', "RUNNING", 1.0))
        pid = cur.lastrowid
        db.execute("INSERT INTO workload_runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (pid, "demo", "alpine", "[]", None, None, "container", "RUNNING", "x", "", 1.0))
    observations = iter([{"status": "OFFLINE"}, {"status": "ONLINE"}])
    monkeypatch.setattr(orch.ops, "discover_nodes", lambda timeout=4: {"worker": next(observations)})
    result = orch.recover_failed_node_workload(pid)
    assert result["state"] == "blocked"
    assert result["observations"] == ["OFFLINE", "ONLINE"]
