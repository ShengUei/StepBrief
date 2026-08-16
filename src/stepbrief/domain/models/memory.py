from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class MemoryQuery:
    scope: str
    scope_id: str
    memory_type: str | None
    keys: tuple[str, ...]


@dataclass(frozen=True)
class MemoryDocument:
    schema_version: str
    memory_id: str
    scope: str
    scope_id: str
    memory_type: str
    content: Mapping[str, Any]
    provenance: Mapping[str, Any]
    tags: tuple[str, ...]
    content_hash: str


@dataclass(frozen=True)
class ValidatedMemoryProposal:
    request_id: str
    proposal_index: int
    scope: str
    scope_id: str
    memory_type: str
    content: Mapping[str, Any]
    tags: tuple[str, ...]

