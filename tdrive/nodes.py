"""Authenticated remote compute-node agent for T-Drive.

The agent exposes health and hardware inventory, static-site deployment, and a
constrained container lifecycle API. It never accepts arbitrary remote shell
commands, host mounts, environment injection, or privileged container settings.
Non-loopback listeners require TLS certificates.
"""
from __future__ import annotations
import hmac, json, os, platform, ssl, tempfile, time, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlparse, quote

from .compute import hardware_info
from .infra import Infrastructure, safe_name


def _loopback(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


class NodeAgent:
    def __init__(self, token: str):
        if not token or len(token) < 24:
            raise ValueError("Node token must contain at least 24 characters")
        self._token = token.encode("utf-8")

    def server(self, host="127.0.0.1", port=8790, certfile=None, keyfile=None, workspace=".", max_upload_bytes=200*1024*1024):
        if not _loopback(host) and not (certfile and keyfile):
            raise ValueError("Non-loopback node agents require TLS certfile and keyfile")
        token = self._token
        infra = Infrastructure(workspace)
        class Handler(BaseHTTPRequestHandler):
            def _authorized(self):
                supplied = self.headers.get("Authorization", "")
                expected = "Bearer " + token.decode("utf-8")
                return hmac.compare_digest(supplied, expected)
            def _json(self, status, payload):
                body = json.dumps(payload).encode()
                self.send_response(status); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
            def do_GET(self):
                if not self._authorized(): self.send_error(401); return
                if self.path == "/v1/health":
                    payload = {"ok": True, "time": time.time(), "node": platform.node()}
                elif self.path == "/v1/info":
                    payload = {"ok": True, "node": platform.node(), "hardware": hardware_info()}
                elif self.path == "/v1/containers":
                    from .containers import ContainerManager
                    try: payload = {"ok": True, "containers": ContainerManager(infra.workspace).list()}
                    except Exception as exc: self._json(503, {"ok": False, "error": str(exc)}); return
                elif self.path.startswith("/v1/containers/"):
                    from .containers import ContainerManager
                    name = self.path.removeprefix("/v1/containers/")
                    try: payload = {"ok": True, "container": ContainerManager(infra.workspace).inspect(name)}
                    except Exception as exc: self._json(404, {"ok": False, "error": str(exc)}); return
                else:
                    self.send_error(404); return
                self._json(200, payload)
            def do_POST(self):
                if not self._authorized(): self.send_error(401); return
                if self.path == "/v1/containers/run":
                    from .containers import ContainerManager
                    try:
                        length = int(self.headers.get("Content-Length", "-1"))
                        if length < 1 or length > 64 * 1024:
                            self._json(413, {"ok": False, "error": "request body outside limit"}); return
                        if self.headers.get_content_type() != "application/json":
                            self._json(415, {"ok": False, "error": "application/json required"}); return
                        raw = self.rfile.read(length)
                        if len(raw) != length: self._json(400, {"ok": False, "error": "incomplete request body"}); return
                        data = json.loads(raw)
                        if not isinstance(data, dict) or set(data) - {"name", "image", "ports", "memory", "cpus"}:
                            raise ValueError("unsupported container deployment fields")
                        if not isinstance(data.get("ports", []), list) or len(data.get("ports", [])) > 32:
                            raise ValueError("ports must be a list of at most 32 mappings")
                        if data.get("memory") and not isinstance(data["memory"], str): raise ValueError("memory must be a string")
                        if data.get("cpus") is not None and (isinstance(data["cpus"], bool) or not isinstance(data["cpus"], (int, float))):
                            raise ValueError("cpus must be numeric")
                        result = ContainerManager(infra.workspace).run(
                            data.get("name", ""), data.get("image", ""),
                            ports=data.get("ports", []), memory=data.get("memory"), cpus=data.get("cpus"))
                        self._json(200, {"ok": True, "container": result})
                    except (ValueError, TypeError, json.JSONDecodeError) as exc:
                        self._json(400, {"ok": False, "error": str(exc)})
                    except Exception as exc:
                        self._json(503, {"ok": False, "error": str(exc)})
                    return
                if self.path.startswith("/v1/containers/") and self.path.endswith("/stop"):
                    from .containers import ContainerManager
                    name = self.path[len("/v1/containers/"):-len("/stop")].strip("/")
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if length > 1024: self._json(413, {"ok": False, "error": "request body too large"}); return
                        body = self.rfile.read(length) if length else b"{}"
                        data = json.loads(body)
                        if not isinstance(data, dict) or set(data) - {"remove"} or not isinstance(data.get("remove", False), bool):
                            raise ValueError("only a boolean remove field is supported")
                        stopped = ContainerManager(infra.workspace).stop(name, remove=data.get("remove", False))
                        self._json(200, {"ok": True, "name": name, "stopped": stopped})
                    except (ValueError, TypeError, json.JSONDecodeError) as exc:
                        self._json(400, {"ok": False, "error": str(exc)})
                    except Exception as exc:
                        self._json(503, {"ok": False, "error": str(exc)})
                    return
                if not self._authorized(): self.send_error(401); return
                prefix = "/v1/deploy/static/"
                if not self.path.startswith(prefix): self.send_error(404); return
                try:
                    name = safe_name(self.path[len(prefix):])
                    length = int(self.headers.get("Content-Length", "-1"))
                    if length < 1 or length > max_upload_bytes:
                        self._json(413, {"ok": False, "error": "archive size outside configured limit"}); return
                    if self.headers.get_content_type() != "application/zip":
                        self._json(415, {"ok": False, "error": "application/zip required"}); return
                    raw = self.rfile.read(length)
                    if len(raw) != length: self._json(400, {"ok": False, "error": "incomplete request body"}); return
                    with tempfile.TemporaryDirectory(prefix="tdrive-node-deploy-") as td:
                        archive = Path(td) / "site.zip"; archive.write_bytes(raw)
                        extract = Path(td) / "site"; extract.mkdir()
                        total = 0
                        with zipfile.ZipFile(archive) as zf:
                            infos = zf.infolist()
                            if len(infos) > 10000: raise ValueError("too many archive entries")
                            for info in infos:
                                member = PurePosixPath(info.filename)
                                mode = (info.external_attr >> 16) & 0o170000
                                if member.is_absolute() or ".." in member.parts or "\\" in info.filename or ":" in info.filename or mode == 0o120000:
                                    raise ValueError("unsafe archive member")
                                total += info.file_size
                                if total > 1024*1024*1024: raise ValueError("expanded archive exceeds 1 GiB")
                                dest = (extract / Path(*member.parts)).resolve()
                                if dest != extract and extract not in dest.parents: raise ValueError("archive path escapes deployment")
                            zf.extractall(extract)
                        if not (extract / "index.html").is_file(): raise ValueError("static site must contain index.html")
                        deployed = infra.deploy_static(extract, name)
                    self._json(200, {"ok": True, "name": name, "path": str(deployed)})
                except (ValueError, OSError, zipfile.BadZipFile) as exc:
                    self._json(400, {"ok": False, "error": str(exc)})
            def log_message(self, *args): pass
        server = ThreadingHTTPServer((host, int(port)), Handler)
        if certfile and keyfile:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(certfile, keyfile)
            server.socket = context.wrap_socket(server.socket, server_side=True)
        return server


class NodeRegistry:
    def __init__(self, workspace: str | Path):
        self.root = Path(workspace).expanduser().resolve() / ".tdrive-infrastructure"
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "nodes.json"

    def _read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError: return {}

    def add(self, name: str, url: str, token_env: str = "TDRIVE_NODE_TOKEN"):
        name = safe_name(name)
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Node URL must be an http(s) URL without embedded credentials")
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            raise ValueError("Node URL must contain only scheme, host and optional port")
        if parsed.scheme == "http" and not _loopback(parsed.hostname):
            raise ValueError("Remote nodes must use HTTPS; HTTP is allowed only for loopback")
        if not token_env.isidentifier(): raise ValueError("Invalid token environment variable name")
        data = self._read(); data[name] = {"url": url.rstrip("/"), "token_env": token_env, "added": time.time()}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try: os.chmod(tmp, 0o600)
        except OSError: pass
        tmp.replace(self.path)
        return data[name]

    def list(self):
        return [{"name": n, **v} for n, v in sorted(self._read().items())]

    def check(self, name: str, endpoint="info", timeout=5):
        name = safe_name(name)
        node = self._read().get(name)
        if not node: raise KeyError(f"Unknown node: {name}")
        token = os.environ.get(node["token_env"])
        if not token: raise RuntimeError(f"Set environment variable {node['token_env']} for node authentication")
        if endpoint not in {"health", "info"}: raise ValueError("endpoint must be health or info")
        req = Request(node["url"] + "/v1/" + endpoint, headers={"Authorization": "Bearer " + token,
                                                                  "Accept": "application/json"})
        try:
            with urlopen(req, timeout=timeout) as response:
                if response.status != 200: raise RuntimeError(f"Node returned HTTP {response.status}")
                result = json.loads(response.read(2 * 1024 * 1024))
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError(f"Node check failed: {exc}") from exc
        result["registered_name"] = name
        return result

    def deploy_static(self, node_name: str, app_name: str, source: str | Path, timeout=60, max_upload_bytes=200*1024*1024):
        node_name = safe_name(node_name); app_name = safe_name(app_name)
        node = self._read().get(node_name)
        if not node: raise KeyError(f"Unknown node: {node_name}")
        token = os.environ.get(node["token_env"])
        if not token: raise RuntimeError(f"Set environment variable {node['token_env']} for node authentication")
        src = Path(source).expanduser().resolve()
        if not src.is_dir() or not (src / "index.html").is_file():
            raise ValueError("Static site directory must contain index.html")
        import io
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in sorted(src.rglob("*")):
                if path.is_symlink(): raise ValueError("Static deployment refuses symbolic links")
                if path.is_file(): zf.write(path, path.relative_to(src).as_posix())
        payload = buffer.getvalue()
        if len(payload) > max_upload_bytes: raise ValueError("Deployment archive exceeds configured upload limit")
        req = Request(node["url"] + "/v1/deploy/static/" + quote(app_name, safe=""), data=payload,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/zip",
                               "Content-Length": str(len(payload))}, method="POST")
        try:
            with urlopen(req, timeout=timeout) as response:
                result = json.loads(response.read(1024 * 1024))
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError(f"Remote deployment failed: {exc}") from exc
        if not result.get("ok"): raise RuntimeError(result.get("error", "Remote deployment failed"))
        result["registered_node"] = node_name
        return result

    def _request_json(self, node_name: str, path: str, payload: dict | None = None, timeout: float = 30):
        node_name = safe_name(node_name)
        node = self._read().get(node_name)
        if not node: raise KeyError(f"Unknown node: {node_name}")
        token = os.environ.get(node["token_env"])
        if not token: raise RuntimeError(f"Set environment variable {node['token_env']} for node authentication")
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
        if data is not None: headers["Content-Type"] = "application/json"
        req = Request(node["url"] + path, data=data, headers=headers, method="POST" if data is not None else "GET")
        try:
            with urlopen(req, timeout=timeout) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024: raise RuntimeError("Node response exceeded 2 MiB")
                result = json.loads(raw)
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError(f"Node request failed: {exc}") from exc
        if not isinstance(result, dict) or not result.get("ok"):
            raise RuntimeError(result.get("error", "Remote node operation failed") if isinstance(result, dict) else "Invalid node response")
        return result

    def deploy_container(self, node_name: str, name: str, image: str, *, ports=(), memory=None, cpus=None, timeout=300):
        name = safe_name(name)
        if not isinstance(image, str) or not image or len(image) > 512 or image.startswith("-") or "\0" in image:
            raise ValueError("Invalid container image reference")
        if len(ports) > 32: raise ValueError("At most 32 port mappings are supported")
        payload = {"name": name, "image": image, "ports": list(ports), "memory": memory, "cpus": cpus}
        return self._request_json(node_name, "/v1/containers/run", payload, timeout)

    def remote_containers(self, node_name: str, timeout=30):
        return self._request_json(node_name, "/v1/containers", timeout=timeout).get("containers", [])

    def remote_container_inspect(self, node_name: str, name: str, timeout=30):
        name = safe_name(name)
        return self._request_json(node_name, "/v1/containers/" + quote(name, safe=""), timeout=timeout).get("container", {})

    def remote_container_stop(self, node_name: str, name: str, *, remove=False, timeout=30):
        name = safe_name(name)
        return self._request_json(node_name, "/v1/containers/" + quote(name, safe="") + "/stop", {"remove": bool(remove)}, timeout)

