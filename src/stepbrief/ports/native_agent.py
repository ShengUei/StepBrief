from typing import Protocol

from stepbrief.domain.models.resources import AgentRef, ResolvedAgent


class NativeAgentPort(Protocol):
    def resolve(self, ref: AgentRef, workflow_id: str) -> ResolvedAgent:
        ...

    def resolve_variants(
        self,
        ref: AgentRef,
        workflow_id: str,
    ) -> tuple[ResolvedAgent, ...]:
        ...
