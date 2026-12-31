from dataclasses import dataclass
from typing import Any

@dataclass
class RemoteObject:
    object_id: str
    name: str
    size: int
    sha256: str
    metadata: dict[str, Any]
