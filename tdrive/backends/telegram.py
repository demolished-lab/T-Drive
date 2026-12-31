from __future__ import annotations
import asyncio, io, json, threading
from pathlib import Path
from telethon import TelegramClient
from .base import StorageBackend
from ..retry import PermanentError

TAG = "tdrive-manifest-v3"

class TelegramBackend(StorageBackend):
    """Blobs and manifests are documents in a channel the user owns.
    One event loop on one thread: a Telethon client cannot move between loops."""
    name = "telegram"

    def __init__(self, api_id: int, api_hash: str, session: str, channel: str, chunk_size: int = 0):
        if not api_id or not api_hash or not channel:
            raise ValueError("Configure Telegram API ID, API hash and private channel first.")
        self.args = (session, api_id, api_hash)
        self.channel = int(channel) if str(channel).lstrip("-").isdigit() else channel
        self.client = None
        self.loop = asyncio.new_event_loop()
        self._closed = False
        self._thread = threading.Thread(
            target=self.loop.run_forever, daemon=True, name="TDriveTelegram"
        )
        self._thread.start()

    def _run(self, make):
        if self._closed:
            raise RuntimeError("Telegram backend is closed.")

        async def wrapper():
            if self.client is None:
                client = TelegramClient(*self.args)
                await client.connect()
                if not await client.is_user_authorized():
                    await client.disconnect()
                    raise RuntimeError("Telegram session is not authorized. Run `tdrive telegram-login`.")
                self.client = client
            return await make(self.client)
        return asyncio.run_coroutine_threadsafe(wrapper(), self.loop).result()

    def _send(self, name, data, caption):
        async def go(client):
            buf = io.BytesIO(data); buf.name = name
            msg = await client.send_file(self.channel, buf, caption=caption, force_document=True)
            return str(msg.id)
        return self._run(go)

    def put_blob(self, name, data):
        return self._send(name, data, "")

    def put_manifest(self, name, data):
        return self._send(name, data, TAG)

    def get_blob(self, blob_id, destination: Path):
        async def go(client):
            msg = await client.get_messages(self.channel, ids=int(blob_id))
            if not msg or not msg.media:
                raise PermanentError(f"Telegram chunk message {blob_id} is missing")
            await client.download_media(msg, file=str(destination))
        self._run(go)

    def iter_manifests(self, known):
        async def go(client):
            found = []
            async for msg in client.iter_messages(self.channel, search=TAG):
                if msg.message == TAG and msg.media and str(msg.id) not in known:
                    found.append((str(msg.id), await client.download_media(msg, file=bytes)))
            return found
        return self._run(go)

    def legacy_manifests(self, known):
        async def go(client):
            found = []
            async for msg in client.iter_messages(self.channel, search="manifest"):
                try:
                    d = json.loads(msg.message or "")
                    if d.get("tdrive") != "manifest" or str(msg.id) in known:
                        continue
                    left, chunks = int(d["size"]), []
                    for mid in d["message_ids"]:
                        n = min(left, int(d["chunk_size"])); left -= n
                        chunks.append({"id": str(mid), "size": n})
                    found.append(({"rev": f"legacy-{msg.id}", "legacy": True, "parents": [], "deleted": False,
                                   "path": d["name"], "created_ns": int(msg.date.timestamp() * 1e9),
                                   "size": int(d["size"]), "sha256": d["sha256"], "chunk_size": d["chunk_size"],
                                   "chunks": chunks, "key_id": None, "file_id": d["file"]}, str(msg.id)))
                except (ValueError, KeyError, TypeError):
                    continue
            return found
        return self._run(go)

    def account_tier(self) -> str:
        """'premium' or 'free' — drives the per-message size cap."""
        async def go(client):
            me = await client.get_me()
            return "premium" if getattr(me, "premium", False) else "free"
        return self._run(go)

    def message_sizes(self, ids: list[int]) -> dict[str, int]:
        """Remote document sizes for integrity audits (no download)."""
        async def go(client):
            msgs = await client.get_messages(self.channel, ids=ids)
            return {str(m.id): (m.document.size if m and m.document else 0) for m in msgs if m}
        return self._run(go)

    def close(self):
        """Disconnect the client and stop/join its dedicated event-loop thread."""
        if self._closed:
            return
        try:
            if self.client is not None:
                async def go(client):
                    await client.disconnect()
                self._run(go)
                self.client = None
        finally:
            self._closed = True
            if self.loop.is_running():
                self.loop.call_soon_threadsafe(self.loop.stop)
            if self._thread.is_alive() and threading.current_thread() is not self._thread:
                self._thread.join(timeout=5)
            if not self._thread.is_alive() and not self.loop.is_closed():
                self.loop.close()
