"""Builds the configured object graph for the CLI, GUI and mount process."""
from pathlib import Path
from . import planner
from .backends.manager import BackendManager
from .cache import ChunkCache
from .crypto import load_or_create_key
from .db import Database
from .observer import Observer, RateGovernor
from .store import Store


def make_store(cfg, governor=None, stop=None):
    db = Database(cfg.database)
    backend = BackendManager(cfg).get(cfg.active_backend)
    key = None
    if cfg.encrypt_at_rest:
        # Never silently mint a new key once encrypted data exists.
        used = db.q("SELECT 1 FROM revisions WHERE manifest LIKE '%\"key_id\": \"%' LIMIT 1")
        key = load_or_create_key(cfg.encryption_key_file, create=not used)
    cache = ChunkCache(Path(cfg.cache_dir) / "chunks", cfg.cache_max_mb << 20, cfg.min_free_mb << 20)
    tier = planner.detect_tier(backend, db)
    return Store(backend, db, cache, key, cfg.chunk_size_mb << 20, cfg.transfer_workers,
                 max_blob_size=planner.max_blob_size(tier), governor=governor, stop=stop)


def make_governor(cfg, db):
    return RateGovernor(db, pacing_ms=cfg.pacing_ms)


def make_observer(store, cfg):
    return Observer(store, store.db, store.cache, cfg.staging_dir, cfg)
