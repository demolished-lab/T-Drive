"""SQLite metadata with WAL and versioned migrations."""
from __future__ import annotations
import json, sqlite3
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS = [
 # 1: v0.2 schema
 """
 CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL,
  sha256 TEXT NOT NULL, backend TEXT NOT NULL, object_id TEXT NOT NULL, metadata TEXT NOT NULL,
  synced_at TEXT DEFAULT CURRENT_TIMESTAMP);
 CREATE TABLE IF NOT EXISTS transfers (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL,
  direction TEXT NOT NULL, status TEXT NOT NULL, detail TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
 """,
 # 2: v0.3 revisions, journal, staged writes
 """
 CREATE TABLE IF NOT EXISTS revisions (rev TEXT PRIMARY KEY, backend TEXT NOT NULL, path TEXT NOT NULL,
  created_ns INTEGER NOT NULL, manifest TEXT NOT NULL, remote_id TEXT);
 CREATE TABLE IF NOT EXISTS journal (upload_key TEXT, idx INTEGER, chunk TEXT NOT NULL,
  PRIMARY KEY (upload_key, idx));
 CREATE TABLE IF NOT EXISTS pending (path TEXT PRIMARY KEY, staged TEXT NOT NULL, parent TEXT,
  gen INTEGER NOT NULL DEFAULT 0, error TEXT);
 CREATE TABLE IF NOT EXISTS dirs (path TEXT PRIMARY KEY);
 CREATE TABLE IF NOT EXISTS progress (path TEXT, direction TEXT, done INTEGER, total INTEGER,
  started REAL, updated REAL, PRIMARY KEY (path, direction));
 CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
 """,
 # 3: v0.4 content-addressed blob dedupe, integrity events, observer telemetry
 """
 CREATE TABLE IF NOT EXISTS blobs (sha256 TEXT PRIMARY KEY, remote_id TEXT NOT NULL,
  size INTEGER NOT NULL, created_ns INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS integrity_events (id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT, detail TEXT, created_ns INTEGER NOT NULL);
 CREATE INDEX IF NOT EXISTS idx_revisions_backend_path ON revisions(backend, path);
 """,
]

class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            version = c.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(MIGRATIONS[version:], version + 1):
                c.executescript(f"BEGIN;{script};PRAGMA user_version={number};COMMIT;")

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def q(self, sql, *args):
        with self.connect() as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    def x(self, sql, *args):
        with self.connect() as c:
            c.execute(sql, args)

    def get_file(self, path: str):
        rows = self.q("SELECT * FROM files WHERE path=?", path)
        return rows[0] if rows else None

    def set_file(self, path, size, mtime_ns, sha256, backend, object_id, metadata):
        self.x("INSERT OR REPLACE INTO files(path,size,mtime_ns,sha256,backend,object_id,metadata) "
               "VALUES (?,?,?,?,?,?,?)", path, size, mtime_ns, sha256, backend, object_id, json.dumps(metadata))

    def record_transfer(self, path, direction, status, detail=""):
        self.x("INSERT INTO transfers(path,direction,status,detail) VALUES (?,?,?,?)", path, direction, status, detail)

    def flag(self, k, v=None):
        if v is not None:
            self.x("INSERT OR REPLACE INTO kv VALUES (?,?)", k, v)
        rows = self.q("SELECT v FROM kv WHERE k=?", k)
        return rows[0]["v"] if rows else ""
