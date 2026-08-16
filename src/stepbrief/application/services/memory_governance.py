import re

from stepbrief.domain.models.memory import (
    MemoryDocument,
    MemoryQuery,
    ValidatedMemoryProposal,
)
from stepbrief.domain.models.interaction import InteractionResponse
from stepbrief.domain.errors import ValidationError
from stepbrief.ports.memory import MemoryPort


class MemoryGovernance:
    _SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

    def __init__(self, memory: MemoryPort) -> None:
        self._memory = memory

    def select(self, query: MemoryQuery) -> tuple[MemoryDocument, ...]:
        return self._memory.select(query)

    def validate_proposals(
        self,
        response: InteractionResponse,
    ) -> tuple[ValidatedMemoryProposal, ...]:
        validated = []
        for index, proposal in enumerate(response.memory_proposals):
            required = ("scope", "scopeId", "type", "content")
            if any(key not in proposal for key in required):
                raise ValidationError(f"Memory proposal {index} is incomplete")
            if not isinstance(proposal["content"], dict):
                raise ValidationError(f"Memory proposal {index} content must be an object")
            for field in ("scope", "scopeId", "type"):
                value = proposal[field]
                if not isinstance(value, str) or not self._SAFE_ID.fullmatch(value):
                    raise ValidationError(
                        f"Memory proposal {index} has invalid {field}"
                    )
            validated.append(
                ValidatedMemoryProposal(
                    request_id=response.request_id,
                    proposal_index=index,
                    scope=str(proposal["scope"]),
                    scope_id=str(proposal["scopeId"]),
                    memory_type=str(proposal["type"]),
                    content=dict(proposal["content"]),
                    tags=tuple(str(tag) for tag in proposal.get("tags", [])),
                )
            )
        return tuple(validated)

    def promote(
        self,
        proposal: ValidatedMemoryProposal,
        idempotency_key: str,
    ) -> MemoryDocument:
        return self._memory.promote(proposal, idempotency_key)
