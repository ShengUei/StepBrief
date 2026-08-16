from stepbrief.domain.models.resources import (
    AgentRef,
    ResolvedAgent,
    SkillDocument,
    SkillRef,
)
from stepbrief.ports.native_agent import NativeAgentPort
from stepbrief.ports.skill import SkillPort


class ResourceResolver:
    def __init__(
        self,
        agents: NativeAgentPort,
        skills: SkillPort,
    ) -> None:
        self._agents = agents
        self._skills = skills

    def resolve_agent(self, ref: AgentRef, workflow_id: str) -> ResolvedAgent:
        return self._agents.resolve(ref, workflow_id)

    def resolve_agent_variants(
        self,
        ref: AgentRef,
        workflow_id: str,
    ) -> tuple[ResolvedAgent, ...]:
        return self._agents.resolve_variants(ref, workflow_id)

    def resolve_skills(
        self,
        refs: tuple[SkillRef, ...],
        namespace: str,
    ) -> tuple[SkillDocument, ...]:
        return self._skills.resolve(refs, namespace)
