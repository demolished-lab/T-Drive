from __future__ import annotations
from abc import ABC, abstractmethod
from pathlib import Path

class StorageBackend(ABC):
    """A dumb blob store. Chunking, hashing and encryption live in Store."""
    name: str
    max_blob_size: int = 1900 * 1024 * 1024

    @abstractmethod
    def put_blob(self, name: str, data: bytes) -> str: ...
    @abstractmethod
    def get_blob(self, blob_id: str, destination: Path) -> None: ...
    @abstractmethod
    def put_manifest(self, name: str, data: bytes) -> str: ...
    @abstractmethod
    def iter_manifests(self, known: set[str]):
        """Yield (remote_id, bytes) for manifests not in `known`."""
    def legacy_manifests(self, known: set[str]):
        return []
    def close(self):
        pass
