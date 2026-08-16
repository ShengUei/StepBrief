from typing import Protocol

from stepbrief.domain.models.memory import (
    MemoryDocument,
    MemoryQuery,
    ValidatedMemoryProposal,
)


class MemoryPort(Protocol):
    def select(self, query: MemoryQuery) -> tuple[MemoryDocument, ...]:
        ...

    def promote(
        self,
        proposal: ValidatedMemoryProposal,
        idempotency_key: str,
    ) -> MemoryDocument:
        ...

