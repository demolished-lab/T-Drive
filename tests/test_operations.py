import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tdrive.infra import Infrastructure
from tdrive.operations import Operations


class OkHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *args): pass


def test_health_and_policy_persistence(tmp_path):
    infra = Infrastructure(tmp_path)
    infra.create_service("demo", ["python", "-c", "import time; time.sleep(30)"])
    infra.start_service("demo")
    try:
        ops = Operations(tmp_path, infra)
        assert ops.check_service("demo")["status"] == "HEALTHY"
        policy = ops.set_recovery_policy("demo", enabled=True, consecutive_failures=1)
        assert policy["enabled"] == 1
        assert Operations(tmp_path).recovery_policy("demo")["enabled"] == 1
    finally:
        infra.stop_service("demo")


def test_http_health_probe(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), OkHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    infra = Infrastructure(tmp_path)
    infra.create_service("web", ["python", "-c", "import time; time.sleep(30)"], port=server.server_address[1])
    infra.start_service("web")
    try:
        assert Operations(tmp_path, infra).check_service("web")["status"] == "HEALTHY"
    finally:
        infra.stop_service("web"); server.shutdown(); server.server_close(); thread.join(2)


def test_scheduler_reserves_and_releases(tmp_path):
    ops = Operations(tmp_path)
    nodes = {"small": {"status": "ONLINE", "cpu_count": 2, "ram_available_bytes": 4 * 1024**3,
                        "gpus": [], "runtimes": {"ollama": "/bin/ollama"}},
             "large": {"status": "ONLINE", "cpu_count": 8, "ram_available_bytes": 16 * 1024**3,
                        "gpus": [{"memory_free_mib": 8192}], "runtimes": {"ollama": "/bin/ollama"}}}
    placed = ops.place_workload("inference", {"cpu": 2, "memory_bytes": 6 * 1024**3,
                                  "gpu_memory_bytes": 4 * 1024**3, "runtime": "ollama"}, nodes)
    assert placed["state"] == "RESERVED" and placed["node"] == "large"
    assert ops.release_placement(placed["id"]) is True
    assert ops.release_placement(placed["id"]) is False


def test_scheduler_pending_when_no_eligible_node(tmp_path):
    ops = Operations(tmp_path)
    result = ops.place_workload("big", {"cpu": 99}, {"offline": {"status": "OFFLINE", "cpu_count": 128}})
    assert result["state"] == "PENDING"


def test_validation_and_dashboard(tmp_path):
    ops = Operations(tmp_path)
    ops.infra.create_service("x", ["python", "-c", "pass"])
    with pytest.raises(ValueError):
        ops.set_recovery_policy("x", enabled=True, max_restarts=0)
    assert ops.dashboard()["version"] == "1.8.0"


def test_concurrent_reservations_do_not_oversubscribe(tmp_path):
    ops = Operations(tmp_path)
    nodes = {"one": {"status": "ONLINE", "cpu_count": 2,
                     "ram_available_bytes": 4 * 1024**3, "gpus": [], "runtimes": {}}}
    barrier = threading.Barrier(2)
    results = []
    def reserve(label):
        barrier.wait()
        results.append(ops.place_workload(label, {"cpu": 2, "memory_bytes": 3 * 1024**3}, nodes))
    threads = [threading.Thread(target=reserve, args=(f"job-{i}",)) for i in range(2)]
    for thread in threads: thread.start()
    for thread in threads: thread.join(5)
    assert sum(result["state"] == "RESERVED" for result in results) == 1
    assert sum(result["state"] == "PENDING" for result in results) == 1


def test_monitor_cycle_refreshes_local_node(tmp_path):
    result = Operations(tmp_path).run_cycle()
    assert result["nodes"]["local"] == "ONLINE"
    assert result["services"] == []
