"""Loopback HTTP byte-range streaming for files stored by T-Drive.

The server reads bounded ranges from the storage engine, so media clients can
seek and start playback without materializing the entire remote file. Bind to
127.0.0.1 by default; exposing it to a network requires an authenticated proxy.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote


def _parse_range(value: str | None, size: int) -> tuple[int, int] | None:
    """Return inclusive (start, end) for a single RFC 7233 byte range."""
    if not value:
        return None
    if not value.startswith("bytes=") or "," in value:
        raise ValueError("Only one byte range is supported")
    spec = value[6:].strip()
    if "-" not in spec:
        raise ValueError("Malformed byte range")
    first, last = spec.split("-", 1)
    if not first:
        suffix = int(last)
        if suffix <= 0:
            raise ValueError("Invalid suffix range")
        start = max(0, size - suffix)
        end = size - 1
    else:
        start = int(first)
        end = int(last) if last else size - 1
    if start < 0 or start >= size or end < start:
        raise ValueError("Unsatisfiable byte range")
    return start, min(end, size - 1)


def serve_file(store, virtual_path: str, host: str = "127.0.0.1", port: int = 8765,
               block_size: int = 1 << 20) -> ThreadingHTTPServer:
    """Create (but do not start) a threaded HTTP server for one stored file."""
    if not 4096 <= block_size <= 8 << 20:
        raise ValueError("block_size must be between 4 KiB and 8 MiB")
    manifest = store.current().get(virtual_path)
    if manifest is None:
        raise FileNotFoundError(f"Not found in T-Drive: {virtual_path}")
    size = int(manifest["size"])
    filename = virtual_path.rsplit("/", 1)[-1] or "download"

    class Handler(BaseHTTPRequestHandler):
        server_version = "TDriveStream/0.9"

        def log_message(self, fmt, *args):
            return  # avoid leaking paths and request details to console logs

        def do_HEAD(self):
            self._headers_only()

        def _headers_only(self):
            self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(filename)}")
            self.end_headers()

        def do_GET(self):
            if self.path not in ("/", "/file"):
                self.send_error(404)
                return
            try:
                selected = _parse_range(self.headers.get("Range"), size)
            except (ValueError, TypeError):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if selected is None:
                start, end, status = 0, size - 1, 200
            else:
                start, end = selected
                status = 206
            length = max(0, end - start + 1)
            self.send_response(status)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(filename)}")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            offset = start
            while offset <= end:
                amount = min(block_size, end - offset + 1)
                data = store.read(manifest, offset, amount)
                if not data:
                    break
                self.wfile.write(data)
                offset += len(data)

    return ThreadingHTTPServer((host, int(port)), Handler)
