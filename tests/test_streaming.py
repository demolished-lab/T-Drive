import threading
import urllib.request

import pytest

from tdrive.streaming import _parse_range, serve_file


class FakeStore:
    def __init__(self, data):
        self.data = data
        self.manifest = {"size": len(data), "path": "media/sample.bin"}
        self.calls = []

    def current(self):
        return {"media/sample.bin": self.manifest}

    def read(self, manifest, offset, size):
        self.calls.append((offset, size))
        return self.data[offset:offset + size]


def test_parse_range_forms():
    assert _parse_range("bytes=2-5", 10) == (2, 5)
    assert _parse_range("bytes=7-", 10) == (7, 9)
    assert _parse_range("bytes=-3", 10) == (7, 9)
    assert _parse_range(None, 10) is None
    with pytest.raises(ValueError):
        _parse_range("bytes=10-", 10)
    with pytest.raises(ValueError):
        _parse_range("bytes=0-1,4-5", 10)


def test_http_range_stream_reads_only_requested_bytes():
    data = bytes(range(256)) * 128
    store = FakeStore(data)
    server = serve_file(store, "media/sample.bin", port=0, block_size=4096)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_address[1]}/file",
            headers={"Range": "bytes=100-999"},
        )
        with urllib.request.urlopen(request, timeout=3) as response:
            body = response.read()
            assert response.status == 206
            assert response.headers["Content-Range"] == f"bytes 100-999/{len(data)}"
            assert body == data[100:1000]
        assert sum(size for _, size in store.calls) == 900
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_unknown_file_fails():
    with pytest.raises(FileNotFoundError):
        serve_file(FakeStore(b"x"), "missing.bin", port=0)
