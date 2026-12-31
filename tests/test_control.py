import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from tdrive.control import CloudControl

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *args): pass

def test_route_registry_and_caddy_render(tmp_path):
    c = CloudControl(tmp_path)
    route = c.add("site", "example.com", "http://127.0.0.1:8080")
    assert route["domain"] == "example.com"
    assert "example.com {" in c.render_caddyfile()
    assert "reverse_proxy http://127.0.0.1:8080" in c.render_caddyfile()
    assert c.remove("site") is True and c.remove("site") is False

def test_rejects_unsafe_backends_and_duplicate_domains(tmp_path):
    c = CloudControl(tmp_path)
    for backend in ("https://127.0.0.1:8000", "http://user:pass@127.0.0.1:8000", "http://0.0.0.0:8000", "http://127.0.0.1:8000/admin"):
        with pytest.raises(ValueError): c.add("bad", "bad.example.com", backend)
    c.add("one", "same.example.com", "http://127.0.0.1:8001")
    with pytest.raises(ValueError): c.add("two", "same.example.com", "http://127.0.0.1:8002")

def test_health_check(tmp_path):
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        c = CloudControl(tmp_path)
        c.add("ok", "ok.example.com", f"http://127.0.0.1:{server.server_port}")
        result = c.check()[0]
        assert result["healthy"] and result["status"] == 200
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)
