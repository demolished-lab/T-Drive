"""Dashboard. The mount runs as its own process; the two share state through SQLite,
so this window stays responsive during transfers."""
from __future__ import annotations
import os, subprocess, sys, threading, time, tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from pathlib import Path
from .app import make_store
from .cache import ChunkCache
from .config import APP_DIR, Config
from .crypto import export_recovery_key, load_or_create_key
from .db import Database
from .drive import mount_workspace, unmount_workspace
from .sync import SyncEngine

def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = Config.load()
        self.db = Database(self.cfg.database)
        self.cache = ChunkCache.__new__(ChunkCache)  # usage/eviction only; must not delete live .tmp files
        self.cache.root = Path(self.cfg.cache_dir) / "chunks"
        self.cache.root.mkdir(parents=True, exist_ok=True)
        self.cache.lock = threading.Lock()
        self.cache.max_bytes, self.cache.min_free = self.cfg.cache_max_mb << 20, self.cfg.min_free_mb << 20
        self.proc = None
        self.title("T-Drive"); self.geometry("860x540")
        bar = ttk.Frame(self, padding=8); bar.pack(fill="x")
        for text, command in (("Mount", self.mount), ("Unmount", self.unmount), ("Pause", lambda: self.pause("1")),
                              ("Resume", lambda: self.pause("0")), ("Retry failed", self.retry),
                              ("Sync workspace", self.sync), ("Clear cache", self.clear),
                              ("Recovery key", self.recovery)):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=2)
        folder = ttk.Frame(self, padding=(8, 0)); folder.pack(fill="x")
        ttk.Label(folder, text="Folder mode (v0.2):").pack(side="left")
        for text, command in (("Map folder as drive", self.map_folder), ("Unmap", self.unmap_folder),
                              ("Open workspace", self.open_workspace)):
            ttk.Button(folder, text=text, command=command).pack(side="left", padx=2)
        self.auto = tk.BooleanVar()
        ttk.Checkbutton(folder, text="Auto-sync", variable=self.auto).pack(side="left", padx=8)
        self.last_sync, self.syncing = 0.0, False
        self.status = tk.StringVar()
        ttk.Label(self, textvariable=self.status, padding=8).pack(anchor="w")
        tabs = ttk.Notebook(self); tabs.pack(fill="both", expand=True, padx=8, pady=8)
        self.views = {}
        for name, columns in (("Transfers", ("File", "Direction", "Done", "Speed", "ETA")),
                              ("Queue", ("File", "Error")), ("History", ("Time", "File", "Status", "Detail"))):
            tree = ttk.Treeview(tabs, columns=columns, show="headings")
            for c in columns:
                tree.heading(c, text=c)
            tabs.add(tree, text=name); self.views[name] = tree
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def fill(self, name, rows):
        tree = self.views[name]
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", "end", values=row)

    def refresh(self):
        rows = []
        for r in self.db.q("SELECT * FROM progress ORDER BY updated DESC LIMIT 100"):
            elapsed = max(r["updated"] - r["started"], 0.001)
            speed = r["done"] / elapsed if elapsed > 0.5 else 0
            active = r["done"] < r["total"] and time.time() - r["updated"] < 60
            eta = f"{(r['total'] - r['done']) / speed:.0f}s" if active and speed else ""
            rows.append((r["path"], r["direction"], f"{100 * r['done'] // max(r['total'], 1)}%",
                         human(speed) + "/s" if active and speed else "", eta))
        self.fill("Transfers", rows)
        self.fill("Queue", [(r["path"], r["error"] or "") for r in self.db.q("SELECT * FROM pending")])
        self.fill("History", [(r["updated_at"], r["path"], r["status"], r["detail"]) for r in
                              self.db.q("SELECT * FROM transfers ORDER BY id DESC LIMIT 100")])
        from .launcher import _drive_root, _running
        mounted = _drive_root(self.cfg.drive_letter).exists()
        from .observer import Observer, human as h
        snap = Observer(None, self.db, self.cache, self.cfg.staging_dir, self.cfg).sample()
        reason = f" | Watchdog: {snap.reason}" if snap.reason else ""
        self.status.set(
            f"Drive {self.cfg.drive_letter} ({h(snap.virtual_total)} virtual): "
            f"{'mount process running' if mounted else 'not mounted'}   "
            f"Remote used: {h(snap.remote_used)} ({snap.tier})   "
            f"Local free: {h(snap.local_free)}   Cache: {h(snap.cache_used)}   "
            f"{'PAUSED' if snap.paused else ''}{reason}")
        if self.proc is not None and self.proc.poll() is not None:
            self.proc = None
        if self.auto.get() and not mounted and time.time() - self.last_sync >= self.cfg.sync_interval_seconds:
            self.sync()
        self.after(1500, self.refresh)

    def mount(self):
        if self.proc is None or self.proc.poll() is not None:
            # Run the one-click launcher in its own console so first-time phone
            # authentication has a visible prompt; the mount itself detaches.
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.name == "nt" else 0
            self.proc = subprocess.Popen([sys.executable, "-m", "tdrive.launcher", "start"],
                                         creationflags=flags)
            self.after(6000, lambda: self.proc and self.proc.poll() is not None and messagebox.showerror(
                "Mount failed", f"See {APP_DIR / 'mount.log'}. Complete phone sign-in and make sure "
                                f"{self.cfg.drive_letter} is free."))

    def unmount(self):
        from .launcher import _drive_root, _running, stop
        if _drive_root(self.cfg.drive_letter).exists() or _running():
            if self.db.q("SELECT 1 FROM pending") and not messagebox.askyesno(
                    "Uploads pending", "Unsent files stay queued locally until the next mount. Unmount?"):
                return
            stop()
        self.proc = None

    def pause(self, value):
        self.db.flag("paused", value)
        if value == "0":
            self.db.flag("paused_auto", "0")
            self.db.flag("pause_reason", "")
            self.db.flag("rate_wait_until", "0")

    def retry(self):
        self.db.x("UPDATE pending SET error=NULL")
        self.pause("0")

    def sync(self):
        from .launcher import _drive_root, _running
        if _drive_root(self.cfg.drive_letter).exists() or _running():
            messagebox.showinfo("Sync", "Unmount first: the Telegram session allows one process at a time.")
            return
        if self.syncing:
            return
        self.syncing, self.last_sync = True, time.time()
        def work():
            try:
                store = make_store(self.cfg)
                SyncEngine(self.cfg.workspace, store.backend, store.db, store=store).sync_bidirectional()
                store.close(); store.backend.close()
            except Exception as exc:
                self.db.record_transfer("(workspace)", "sync", "failed", str(exc))
            finally:
                self.syncing = False
        threading.Thread(target=work, daemon=True).start()

    def _try(self, fn):
        try:
            fn()
        except Exception as exc:
            messagebox.showerror("T-Drive", str(exc))

    def map_folder(self):
        Path(self.cfg.workspace).mkdir(parents=True, exist_ok=True)
        self._try(lambda: mount_workspace(Path(self.cfg.workspace), self.cfg.drive_letter))

    def unmap_folder(self):
        self._try(lambda: unmount_workspace(self.cfg.drive_letter))

    def open_workspace(self):
        if os.name == "nt":
            os.startfile(self.cfg.workspace)
        else:
            messagebox.showinfo("Workspace", self.cfg.workspace)

    def clear(self):
        self.cache.evict(everything=True)

    def recovery(self):
        if messagebox.askyesno("Recovery key", "Show the key that decrypts your files?"):
            simpledialog.askstring("Recovery key", "Copy and store offline:",
                                   initialvalue=export_recovery_key(load_or_create_key(self.cfg.encryption_key_file)))

    def close(self):
        self.unmount()
        if self.proc is None:
            self.destroy()

def main():
    App().mainloop()
