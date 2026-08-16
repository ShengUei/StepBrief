import json
import os
from pathlib import Path
import re
from uuid import uuid4

from stepbrief.adapters.filesystem.structured_data import content_hash
from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.memory import (
    MemoryDocument,
    MemoryQuery,
    ValidatedMemoryProposal,
)


class JsonMemoryAdapter:
    _SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

    def __init__(self, memory_root: Path) -> None:
        self._root = memory_root.resolve()

    def select(self, query: MemoryQuery) -> tuple[MemoryDocument, ...]:
        documents: list[MemoryDocument] = []
        if not self._root.exists():
            return ()
        for path in sorted(self._root.rglob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict):
                continue
            if data.get("scope") != query.scope or data.get("scopeId") != query.scope_id:
                continue
            if query.memory_type and data.get("type") != query.memory_type:
                continue
            content = data.get("content", {})
            if query.keys and not any(key in content for key in query.keys):
                continue
            documents.append(self._from_data(data))
        return tuple(documents)

    def promote(
        self,
        proposal: ValidatedMemoryProposal,
        idempotency_key: str,
    ) -> MemoryDocument:
        for field, value in (
            ("scope", proposal.scope),
            ("scope_id", proposal.scope_id),
            ("memory_type", proposal.memory_type),
            ("idempotency_key", idempotency_key),
        ):
            if not self._SAFE_ID.fullmatch(value):
                raise ValidationError(f"Invalid memory {field}: {value!r}")
        memory_id = f"memory-{idempotency_key}"
        data = {
            "schemaVersion": "1.0",
            "memoryId": memory_id,
            "scope": proposal.scope,
            "scopeId": proposal.scope_id,
            "type": proposal.memory_type,
            "content": dict(proposal.content),
            "provenance": {
                "requestId": proposal.request_id,
                "proposalIndex": proposal.proposal_index,
            },
            "tags": list(proposal.tags),
        }
        data["contentHash"] = content_hash(data)
        path = self._root / proposal.scope / proposal.scope_id / f"{memory_id}.json"
        if path.exists():
            return self._from_data(json.loads(path.read_text(encoding="utf-8")))
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
        return self._from_data(data)

    @staticmethod
    def _from_data(data: dict) -> MemoryDocument:
        return MemoryDocument(
            schema_version=str(data.get("schemaVersion", "1.0")),
            memory_id=str(data["memoryId"]),
            scope=str(data["scope"]),
            scope_id=str(data["scopeId"]),
            memory_type=str(data["type"]),
            content=dict(data.get("content", {})),
            provenance=dict(data.get("provenance", {})),
            tags=tuple(str(tag) for tag in data.get("tags", [])),
            content_hash=str(data.get("contentHash", content_hash(data))),
        )
