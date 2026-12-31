"""Backend contract against a fake Telethon client. Real Telegram is NOT exercised."""
import asyncio, os, types
import pytest
pytest.importorskip("telethon")
from tdrive.backends import telegram as tg
from tdrive.cache import ChunkCache
from tdrive.db import Database
from tdrive.store import Store

MESSAGES = {}

class Fake:
    def __init__(self, *a): self.loop = None
    async def connect(self): self.loop = asyncio.get_running_loop()
    async def is_user_authorized(self): return True
    async def disconnect(self): pass
    async def send_file(self, chan, buf, caption="", force_document=True):
        assert asyncio.get_running_loop() is self.loop
        m = types.SimpleNamespace(id=len(MESSAGES) + 1, message=caption, media=buf.getvalue())
        MESSAGES[m.id] = m
        return m
    async def get_messages(self, chan, ids): return MESSAGES.get(ids)
    async def download_media(self, msg, file):
        if file is bytes: return msg.media
        open(file, "wb").write(msg.media)
    async def iter_messages(self, chan, search):
        for m in reversed(list(MESSAGES.values())):
            if search in m.message: yield m

def test_telegram_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(tg, "TelegramClient", Fake)
    data = os.urandom(5000); source = tmp_path / "f"; source.write_bytes(data)
    def store(n):
        return Store(tg.TelegramBackend(1, "h", "s", "me"), Database(tmp_path / n / "db"),
                     ChunkCache(tmp_path / n / "c", 1 << 30, 0), b"k" * 32, 2048)
    a = store("a"); a.upload(source, "x.bin")
    b = store("b"); assert b.refresh() == 0
    assert b.read(b.current()["x.bin"], 100, 3000) == data[100:3100]
