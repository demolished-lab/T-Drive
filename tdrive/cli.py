from __future__ import annotations
import argparse, json, logging, subprocess, sys
from pathlib import Path
from .app import make_governor, make_observer, make_store
from .config import APP_DIR, Config
from .crypto import export_recovery_key, import_recovery_key, load_or_create_key
from .db import Database
from .defaults import api_credentials
from .drive import mount_workspace, unmount_workspace
from .observer import human
from .onboard import SetupError, ensure_ready
from .sync import SyncEngine

def make_engine(cfg):
    s = make_store(cfg)
    return SyncEngine(Path(cfg.workspace), s.backend, s.db, store=s)


def backup_metadata(cfg, keep: int = 10) -> str | None:
    import shutil, time as _t
    src = Path(cfg.database)
    if not src.exists():
        return None
    backup_dir = src.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    dst = backup_dir / f"tdrive-{int(_t.time())}.sqlite3"
    shutil.copy2(src, dst)
    backups = sorted(backup_dir.glob("tdrive-*.sqlite3"))
    for old in backups[:-keep]:
        old.unlink(missing_ok=True)
    return str(dst)

def main():
    p = argparse.ArgumentParser(prog="tdrive", description="T-Drive hybrid storage")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("init", "setup", "mount", "mount-workspace", "unmount", "sync", "sync-upload", "status",
                 "telegram-login", "export-key", "pause", "resume", "verify", "doctor",
                 "backup-metadata", "selftest"):
        sub.add_parser(name)
    sub.add_parser("import-key").add_argument("recovery_key")
    sub.add_parser("model-list", help="List AI model assets stored in T-Drive")
    mp = sub.add_parser("model-prepare", help="Materialize a stored model locally for inference")
    mp.add_argument("name")
    mp.add_argument("--destination")
    wp = sub.add_parser("workspace-create", help="Create a creative-workspace folder template")
    wp.add_argument("kind", choices=("ai", "video", "audio", "3d", "design", "development"))
    wp.add_argument("name")
    lp = sub.add_parser("llama-server", help="Launch a local llama.cpp server for a prepared model")
    lp.add_argument("model")
    lp.add_argument("--executable", default="llama-server")
    lp.add_argument("--host", default="127.0.0.1")
    lp.add_argument("--port", type=int, default=8080)
    lp.add_argument("--context", type=int, default=8192)
    lp.add_argument("--gpu-layers", type=int, default=-1)
    sub.add_parser("compute-info", help="Detect local CPU, RAM, NVIDIA GPU and runtimes")
    sub.add_parser("runtime-list", help="Detect supported local inference runtimes")
    mc = sub.add_parser("model-check", help="Estimate whether a local model can fit in available memory")
    mc.add_argument("model")
    mc.add_argument("--context", type=int, default=8192)
    mc.add_argument("--reserve-gib", type=float, default=2.0)
    st = sub.add_parser("stream", help="Serve a stored file over local HTTP with byte-range seeking")
    st.add_argument("path", help="Exact T-Drive virtual file path")
    st.add_argument("--host", default="127.0.0.1", help="Bind address (loopback by default)")
    st.add_argument("--port", type=int, default=8765)
    st.add_argument("--block-size", type=int, default=1 << 20)
    cr = sub.add_parser("container-run", help="Run an isolated Docker/Podman workload (loopback ports only)")
    cr.add_argument("name")
    cr.add_argument("image")
    cr.add_argument("--port", action="append", default=[], help="HOST_PORT:CONTAINER_PORT (loopback only)")
    cr.add_argument("--volume", action="append", default=[], help="HOST_PATH:CONTAINER_PATH[:ro|rw]")
    cr.add_argument("--env", action="append", default=[], help="KEY=VALUE (avoid secrets in shell history)")
    cr.add_argument("--memory")
    cr.add_argument("--cpus", type=float)
    cr.add_argument("--runtime", choices=("auto", "docker", "podman"), default="auto")
    cr.add_argument("command", nargs=argparse.REMAINDER)
    cl = sub.add_parser("container-list", help="List local containers")
    cl.add_argument("--runtime", choices=("auto", "docker", "podman"), default="auto")
    cs = sub.add_parser("container-stop", help="Stop a managed container")
    cs.add_argument("name")
    cs.add_argument("--remove", action="store_true")
    cs.add_argument("--runtime", choices=("auto", "docker", "podman"), default="auto")
    ci = sub.add_parser("container-inspect", help="Inspect container health and state")
    ci.add_argument("name")
    ci.add_argument("--runtime", choices=("auto", "docker", "podman"), default="auto")
    cg = sub.add_parser("container-logs", help="Show recent container logs")
    cg.add_argument("name")
    cg.add_argument("--tail", type=int, default=200)
    cg.add_argument("--runtime", choices=("auto", "docker", "podman"), default="auto")
    na = sub.add_parser("node-agent", help="Run an authenticated compute node agent")
    na.add_argument("--host", default="127.0.0.1")
    na.add_argument("--port", type=int, default=8790)
    na.add_argument("--token-env", default="TDRIVE_NODE_TOKEN")
    na.add_argument("--certfile")
    na.add_argument("--keyfile")
    na.add_argument("--workspace", default=None, help="Workspace used for remote deployments")
    nad = sub.add_parser("node-add", help="Register a remote compute node")
    nad.add_argument("name"); nad.add_argument("url"); nad.add_argument("--token-env", default="TDRIVE_NODE_TOKEN")
    sub.add_parser("node-list", help="List registered compute nodes")
    nd = sub.add_parser("node-deploy-static", help="Deploy a static website to a registered remote node")
    nd.add_argument("node"); nd.add_argument("name"); nd.add_argument("source", type=Path)
    nd.add_argument("--timeout", type=float, default=60)
    nc = sub.add_parser("node-check", help="Check remote node health or hardware")
    nc.add_argument("name"); nc.add_argument("--health-only", action="store_true")
    nc.add_argument("--timeout", type=float, default=5)
    ncr = sub.add_parser("node-container-run", help="Deploy a constrained container workload to a remote node")
    ncr.add_argument("node"); ncr.add_argument("name"); ncr.add_argument("image")
    ncr.add_argument("--port", action="append", default=[], help="HOST_PORT:CONTAINER_PORT; remote bind is loopback-only")
    ncr.add_argument("--memory"); ncr.add_argument("--cpus", type=float); ncr.add_argument("--timeout", type=float, default=300)
    ncl = sub.add_parser("node-container-list", help="List containers on a remote node")
    ncl.add_argument("node"); ncl.add_argument("--timeout", type=float, default=30)
    nci = sub.add_parser("node-container-inspect", help="Inspect a remote container")
    nci.add_argument("node"); nci.add_argument("name"); nci.add_argument("--timeout", type=float, default=30)
    ncs = sub.add_parser("node-container-stop", help="Stop a remote container")
    ncs.add_argument("node"); ncs.add_argument("name"); ncs.add_argument("--remove", action="store_true"); ncs.add_argument("--timeout", type=float, default=30)
    ra = sub.add_parser("route-add", help="Register a domain route to a loopback service")
    ra.add_argument("name"); ra.add_argument("domain"); ra.add_argument("backend", help="Loopback origin, e.g. http://127.0.0.1:8080")
    rr = sub.add_parser("route-remove", help="Remove a registered domain route")
    rr.add_argument("name")
    sub.add_parser("route-list", help="List registered domain routes")
    rh = sub.add_parser("route-check", help="Check registered backend health")
    rh.add_argument("--timeout", type=float, default=2.0)
    rc = sub.add_parser("route-caddyfile", help="Render a Caddyfile for operator-managed HTTPS ingress")
    rc.add_argument("--output", type=Path, help="Write file instead of printing")
    # v1.6 infrastructure operations
    sub.add_parser("ops-dashboard", help="Show unified infrastructure operations status")
    ow = sub.add_parser("ops-watch", help="Continuously monitor services and apply enabled recovery policies")
    ow.add_argument("--interval", type=float, default=15.0); ow.add_argument("--timeout", type=float, default=2.0)
    ow.add_argument("--once", action="store_true", help="Run one cycle and exit")
    oh = sub.add_parser("ops-health", help="Probe managed service health")
    oh.add_argument("name", nargs="?"); oh.add_argument("--timeout", type=float, default=2.0)
    orp = sub.add_parser("ops-recovery-policy", help="Configure guarded automatic service recovery")
    orp.add_argument("name"); orp.add_argument("--enable", action="store_true"); orp.add_argument("--disable", action="store_true")
    orp.add_argument("--max-restarts", type=int, default=3); orp.add_argument("--window", type=int, default=300)
    orp.add_argument("--cooldown", type=int, default=60); orp.add_argument("--failures", type=int, default=2)
    ora = sub.add_parser("ops-recover", help="Evaluate and apply a configured recovery policy")
    ora.add_argument("name"); ora.add_argument("--force", action="store_true", help="Bypass consecutive-failure threshold, not restart limits")
    op = sub.add_parser("ops-place", help="Reserve a workload on a resource-compatible node")
    op.add_argument("name"); op.add_argument("--cpu", type=float, default=1); op.add_argument("--memory-bytes", type=int, default=0)
    op.add_argument("--gpu-memory-bytes", type=int, default=0); op.add_argument("--runtime")
    ol = sub.add_parser("ops-release", help="Release a workload resource reservation")
    ol.add_argument("placement_id", type=int)
    # v1.7 workload orchestration
    od = sub.add_parser("ops-dispatch", help="Place and dispatch a constrained container workload")
    od.add_argument("name"); od.add_argument("image"); od.add_argument("--cpu", type=float, default=1)
    od.add_argument("--memory-bytes", type=int, default=0); od.add_argument("--gpu-memory-bytes", type=int, default=0)
    od.add_argument("--runtime"); od.add_argument("--port", action="append", default=[])
    od.add_argument("--memory"); od.add_argument("--cpus", type=float); od.add_argument("--timeout", type=float, default=300)
    osx = sub.add_parser("ops-stop", help="Stop a dispatched workload and release its reservation")
    osx.add_argument("placement_id", type=int); osx.add_argument("--remove", action="store_true")
    odr = sub.add_parser("ops-reconcile", help="Refresh the observed state of dispatched workloads")
    odr.add_argument("--timeout", type=float, default=8)
    ofw = sub.add_parser("ops-failover", help="Recover a workload after two confirmed remote-node OFFLINE probes")
    ofw.add_argument("placement_id", type=int); ofw.add_argument("--timeout", type=float, default=8)
    sub.add_parser("ops-workloads", help="Show dispatched workloads and node maintenance state")
    drain = sub.add_parser("node-drain", help="Prevent new workload placement on a node")
    drain.add_argument("node"); drain.add_argument("--reason", default="operator requested")
    unc = sub.add_parser("node-uncordon", help="Allow new workload placement on a drained node")
    unc.add_argument("node")
    pf = sub.add_parser("prefetch")
    pf.add_argument("path", nargs="?", default="", help="Virtual path to prefetch (default: all files)")
    a = p.parse_args()
    cfg = Config.load()
    if a.cmd in ("ops-dispatch", "ops-stop", "ops-reconcile", "ops-failover", "ops-workloads", "node-drain", "node-uncordon"):
        from .orchestration import Orchestrator
        orch = Orchestrator(cfg.workspace)
        if a.cmd == "ops-dispatch":
            result = orch.place_and_dispatch(a.name, a.image, cpu=a.cpu, memory_bytes=a.memory_bytes,
                gpu_memory_bytes=a.gpu_memory_bytes, runtime=a.runtime, ports=a.port,
                memory=a.memory, cpus=a.cpus, timeout=a.timeout)
        elif a.cmd == "ops-stop": result = orch.stop(a.placement_id, remove=a.remove)
        elif a.cmd == "ops-reconcile": result = orch.reconcile(a.timeout)
        elif a.cmd == "ops-failover": result = orch.recover_failed_node_workload(a.placement_id, timeout=a.timeout)
        elif a.cmd == "ops-workloads": result = orch.status()
        elif a.cmd == "node-drain": result = orch.drain_node(a.node, reason=a.reason)
        else: result = orch.uncordon_node(a.node)
        print(json.dumps(result, indent=2))
        return
    if a.cmd in ("ops-dashboard", "ops-watch", "ops-health", "ops-recovery-policy", "ops-recover", "ops-place", "ops-release"):
        from .operations import Operations
        ops = Operations(cfg.workspace)
        if a.cmd == "ops-dashboard": result = ops.dashboard()
        elif a.cmd == "ops-watch":
            import time as _time
            if not 1 <= a.interval <= 3600 or not 0.1 <= a.timeout <= 30:
                raise SystemExit("--interval must be 1..3600 and --timeout 0.1..30")
            try:
                while True:
                    result = ops.run_cycle(a.timeout)
                    print(json.dumps(result, indent=2), flush=True)
                    if a.once: break
                    _time.sleep(a.interval)
            except KeyboardInterrupt:
                print("T-Drive operations monitor stopped.")
            return
        elif a.cmd == "ops-health": result = ops.check_service(a.name, a.timeout) if a.name else ops.check_all_services(a.timeout)
        elif a.cmd == "ops-recovery-policy":
            if a.disable: enabled = False
            else: enabled = bool(a.enable)
            result = ops.set_recovery_policy(a.name, enabled=enabled, max_restarts=a.max_restarts,
                window_seconds=a.window, cooldown_seconds=a.cooldown, consecutive_failures=a.failures)
        elif a.cmd == "ops-recover": result = ops.apply_recovery(a.name, force=a.force)
        elif a.cmd == "ops-place":
            result = ops.place_workload(a.name, {"cpu": a.cpu, "memory_bytes": a.memory_bytes,
                "gpu_memory_bytes": a.gpu_memory_bytes, "runtime": a.runtime})
        else: result = {"placement_id": a.placement_id, "released": ops.release_placement(a.placement_id)}
        print(json.dumps(result, indent=2))
        return
    if a.cmd in ("route-add", "route-remove", "route-list", "route-check", "route-caddyfile"):
        from .control import CloudControl
        control = CloudControl(cfg.workspace)
        if a.cmd == "route-add": result = control.add(a.name, a.domain, a.backend)
        elif a.cmd == "route-remove": result = {"removed": control.remove(a.name)}
        elif a.cmd == "route-list": result = control.list()
        elif a.cmd == "route-check": result = control.check(a.timeout)
        elif a.output: result = {"written": control.write_caddyfile(a.output)}
        else: result = control.render_caddyfile()
        print(result if isinstance(result, str) else json.dumps(result, indent=2))
        return
    if a.cmd in ("node-agent", "node-add", "node-list", "node-check", "node-deploy-static",
                 "node-container-run", "node-container-list", "node-container-inspect", "node-container-stop"):
        from .nodes import NodeAgent, NodeRegistry
        if a.cmd == "node-agent":
            token = __import__("os").environ.get(a.token_env)
            if not token: raise SystemExit(f"Set {a.token_env} to a random secret of at least 24 characters")
            workspace = a.workspace or str(Config.load().workspace)
            server = NodeAgent(token).server(a.host, a.port, a.certfile, a.keyfile, workspace)
            print(f"T-Drive node agent listening on {a.host}:{server.server_address[1]}")
            try: server.serve_forever()
            except KeyboardInterrupt: pass
            finally: server.server_close()
        else:
            registry = NodeRegistry(cfg.workspace)
            if a.cmd == "node-add": print(json.dumps(registry.add(a.name, a.url, a.token_env), indent=2))
            elif a.cmd == "node-list": print(json.dumps(registry.list(), indent=2))
            elif a.cmd == "node-deploy-static": print(json.dumps(registry.deploy_static(a.node, a.name, a.source, a.timeout), indent=2))
            elif a.cmd == "node-container-run": print(json.dumps(registry.deploy_container(a.node, a.name, a.image, ports=a.port, memory=a.memory, cpus=a.cpus, timeout=a.timeout), indent=2))
            elif a.cmd == "node-container-list": print(json.dumps(registry.remote_containers(a.node, a.timeout), indent=2))
            elif a.cmd == "node-container-inspect": print(json.dumps(registry.remote_container_inspect(a.node, a.name, a.timeout), indent=2))
            elif a.cmd == "node-container-stop": print(json.dumps(registry.remote_container_stop(a.node, a.name, remove=a.remove, timeout=a.timeout), indent=2))
            else: print(json.dumps(registry.check(a.name, "health" if a.health_only else "info", a.timeout), indent=2))
        return
    if a.cmd in ("container-run", "container-list", "container-stop", "container-inspect", "container-logs"):
        from .containers import ContainerManager
        manager = ContainerManager(cfg.workspace, getattr(a, "runtime", "auto"))
        if a.cmd == "container-run":
            command = list(a.command)
            if command and command[0] == "--": command = command[1:]
            result = manager.run(a.name, a.image, ports=a.port, volumes=a.volume, env=a.env,
                                 memory=a.memory, cpus=a.cpus, command=command)
        elif a.cmd == "container-list":
            result = manager.list()
        elif a.cmd == "container-stop":
            result = {"name": a.name, "stopped": manager.stop(a.name, remove=a.remove)}
        elif a.cmd == "container-inspect":
            result = manager.inspect(a.name)
        else:
            result = {"name": a.name, "logs": manager.logs(a.name, a.tail)}
        print(json.dumps(result, indent=2))
        return
    if a.cmd in ("deploy-static", "service-create", "service-start", "service-stop", "infra-list", "web-serve"):
        from .infra import Infrastructure
        infra = Infrastructure(cfg.workspace)
        if a.cmd == "deploy-static":
            print(infra.deploy_static(a.source, a.name))
        elif a.cmd == "service-create":
            try: command = json.loads(a.command_json)
            except json.JSONDecodeError as exc: raise SystemExit(f"Invalid --command-json: {exc}")
            if not isinstance(command, list): raise SystemExit("--command-json must be a JSON array of arguments")
            print(infra.create_service(a.name, command, a.cwd, a.port))
        elif a.cmd == "service-start":
            print(json.dumps(infra.start_service(a.name), indent=2))
        elif a.cmd == "service-stop":
            print("Stopped" if infra.stop_service(a.name) else "Not running")
        elif a.cmd == "infra-list":
            print(json.dumps(infra.list_apps(), indent=2))
        elif a.cmd == "web-serve":
            server = infra.serve_static(a.name, a.host, a.port)
            print(f"Serving {a.name} at http://{a.host}:{server.server_address[1]}/")
            if a.host not in ("127.0.0.1", "localhost", "::1"):
                print("WARNING: listener is reachable on a non-loopback interface; add authentication and TLS before exposing it.")
            try: server.serve_forever()
            except KeyboardInterrupt: pass
            finally: server.server_close()
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(APP_DIR / "tdrive.log", encoding="utf-8")])
    if a.cmd in ("compute-info", "runtime-list", "model-check"):
        from .compute import hardware_info, model_fit, runtime_info
        if a.cmd == "compute-info":
            result = hardware_info()
        elif a.cmd == "runtime-list":
            result = runtime_info()
        else:
            result = model_fit(a.model, a.context, a.reserve_gib)
        print(json.dumps(result, indent=2))
        return
    if a.cmd == "stream":
        from .streaming import serve_file
        store = make_store(cfg)
        try:
            server = serve_file(store, a.path, a.host, a.port, a.block_size)
            print(f"Streaming {a.path} at http://{a.host}:{server.server_address[1]}/file")
            print("Keep this process running; Ctrl+C stops the stream.")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
        finally:
            store.backend.close()
        return
    if a.cmd in ("model-list", "model-prepare", "workspace-create", "llama-server"):
        from .workloads import WorkloadManager
        if a.cmd == "workspace-create":
            manager = WorkloadManager(None, cfg.workspace)
            print(manager.create_workspace(a.kind, a.name))
            return
        if a.cmd == "llama-server":
            process = WorkloadManager.launch_llama_server(a.model, a.executable, a.host,
                                                          a.port, a.context, a.gpu_layers)
            print(json.dumps({"pid": process.pid, "host": a.host, "port": a.port,
                              "model": str(Path(a.model).resolve())}, indent=2))
            return
        store = make_store(cfg)
        try:
            manager = WorkloadManager(store, cfg.workspace)
            if a.cmd == "model-list":
                print(json.dumps(manager.models(), indent=2))
            else:
                print(manager.prepare_model(a.name, a.destination))
        finally:
            store.backend.close()
        return
    if a.cmd == "init":
        Path(cfg.workspace).mkdir(parents=True, exist_ok=True); print("Initialized:", cfg.workspace)
    elif a.cmd == "setup":
        try:
            print(json.dumps(ensure_ready(cfg, interactive=True), indent=2))
        except SetupError as exc:
            print(f"T-Drive setup: {exc}", file=sys.stderr); raise SystemExit(1)
    elif a.cmd == "mount":
        from .vfs import VirtualFS
        from .winfsp_mount import mount_with_winfsp
        # A detached mount has no console for phone input: guide the user to setup.
        try:
            ensure_ready(cfg, interactive=False)
        except SetupError as exc:
            print(f"T-Drive setup needed: {exc}", file=sys.stderr); raise SystemExit(1)
        cfg = Config.load()
        b = backup_metadata(cfg)
        if b:
            print(f"Metadata backup: {b}", flush=True)
        governor = make_governor(cfg, Database(cfg.database))
        store = make_store(cfg, governor=governor)
        observer = make_observer(store, cfg)
        observer.step()  # publish an immediate honest snapshot
        fs = VirtualFS(store, Path(cfg.staging_dir), observer)
        try:
            mount_with_winfsp(fs, cfg.drive_letter, cfg.sync_interval_seconds, cfg.virtual_capacity_pb)
        finally:
            store.backend.close()
    elif a.cmd == "mount-workspace":
        Path(cfg.workspace).mkdir(parents=True, exist_ok=True)
        print("Mounted", mount_workspace(Path(cfg.workspace), cfg.drive_letter))
    elif a.cmd == "unmount":
        unmount_workspace(cfg.drive_letter); print("Unmounted", cfg.drive_letter)
    elif a.cmd == "status":
        store = make_store(cfg)
        snapshot = make_observer(store, cfg).sample()
        print(json.dumps({
            "drive": cfg.drive_letter,
            "backend": cfg.active_backend,
            "encryption": cfg.encrypt_at_rest,
            "telegram_configured": bool(cfg.telegram_api_id and cfg.telegram_api_hash
                                        and cfg.telegram_channel),
            "advertised_capacity": human(snapshot.virtual_total),
            "telegram_tier": snapshot.tier,
            "remote_used": human(snapshot.remote_used),
            "remote_quota": human(snapshot.remote_quota) if snapshot.remote_quota else "none",
            "local_free": human(snapshot.local_free),
            "local_total": human(snapshot.local_total),
            "cache_used": human(snapshot.cache_used),
            "pending": snapshot.pending_count,
            "watchdog_paused": snapshot.paused,
            "watchdog_reason": snapshot.reason,
        }, indent=2))
        store.backend.close()
    elif a.cmd == "sync":
        print(json.dumps(make_engine(cfg).sync_bidirectional(), indent=2))
    elif a.cmd == "sync-upload":
        print(f"Uploaded/verified {len(make_engine(cfg).sync_uploads())} file(s).")
    elif a.cmd == "pause":
        Database(cfg.database).flag("paused", "1")
    elif a.cmd == "resume":
        db = Database(cfg.database)
        db.flag("paused", "0"); db.flag("paused_auto", "0"); db.flag("pause_reason", "")
        db.flag("rate_wait_until", "0")
    elif a.cmd == "export-key":
        print(export_recovery_key(load_or_create_key(cfg.encryption_key_file)))
        print("Keep this offline. Anyone holding it can decrypt your files.", file=sys.stderr)
    elif a.cmd == "import-key":
        import_recovery_key(a.recovery_key, cfg.encryption_key_file); print("Key restored.")
    elif a.cmd == "telegram-login":
        from telethon.sync import TelegramClient
        from .onboard import ensure_api_credentials
        api_id, api_hash = ensure_api_credentials(cfg, interactive=True)
        client = TelegramClient(cfg.telegram_session, api_id, api_hash)
        client.start()
        print("Telegram session authorized."); client.disconnect()
    elif a.cmd == "verify":
        store = make_store(cfg)
        print(json.dumps(store.audit(repair=True), indent=2))
        store.backend.close()
    elif a.cmd == "backup-metadata":
        b = backup_metadata(cfg)
        print(json.dumps({"ok": bool(b), "backup": b}, indent=2))
    elif a.cmd == "prefetch":
        store = make_store(cfg)
        files = store.current()
        targets = {a.path: files[a.path]} if a.path else files
        if a.path and a.path not in files:
            print(f"Not found: {a.path}", file=sys.stderr); raise SystemExit(1)
        for path, m in targets.items():
            for entry in m.get("chunks", []):
                store._chunk_file(entry)
            print(f"prefetched: {path}")
        store.backend.close()
    elif a.cmd == "doctor":
        import os, shutil
        checks = {}
        checks["config"] = "ok"
        checks["drive_letter"] = cfg.drive_letter
        checks["telegram_credentials"] = bool(cfg.telegram_api_id and cfg.telegram_api_hash)
        checks["telegram_channel"] = bool(cfg.telegram_channel)
        checks["session_file"] = Path(cfg.telegram_session + ".session").exists()
        checks["encryption_key"] = Path(cfg.encryption_key_file).exists()
        recovery_copy = Path(cfg.encryption_key_file).parent / "recovery-key.txt"
        checks["recovery_key_copy"] = recovery_copy.exists()
        checks["database"] = Path(cfg.database).exists()
        backups = sorted((Path(cfg.database).parent / "backups").glob("tdrive-*.sqlite3"))
        checks["metadata_backups"] = len(backups)
        checks["latest_metadata_backup"] = str(backups[-1]) if backups else ""
        try:
            free = shutil.disk_usage(Path(cfg.cache_dir)).free
            checks["local_free"] = human(free)
            checks["local_free_ok"] = free >= cfg.min_free_mb * (1 << 20)
        except Exception as e:
            checks["local_free_error"] = str(e)
        if os.name == "nt":
            base = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            checks["winfsp"] = (base / "WinFsp" / "bin" / "winfsp-x64.dll").exists()
        db = Database(cfg.database)
        checks["paused"] = db.flag("paused") == "1"
        checks["pause_reason"] = db.flag("pause_reason") or ""
        checks["pending"] = len(db.q("SELECT path FROM pending"))
        checks["telegram_tier"] = db.flag("telegram_tier") or "unknown"
        print(json.dumps(checks, indent=2))
    elif a.cmd == "selftest":
        script = Path(__file__).resolve().parents[1] / "scripts" / "validate_drive.py"
        if not script.exists():
            print(f"Missing {script}", file=sys.stderr); raise SystemExit(1)
        cmd = [sys.executable, str(script)]
        # Optional drive letter argument: `tdrive selftest --` not supported; use env/default.
        raise SystemExit(subprocess.call(cmd))

if __name__ == "__main__":
    main()
