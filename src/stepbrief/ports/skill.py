from typing import Protocol

from stepbrief.domain.models.resources import SkillDocument, SkillRef


class SkillPort(Protocol):
    def resolve(
        self,
        refs: tuple[SkillRef, ...],
        namespace: str,
    ) -> tuple[SkillDocument, ...]:
        ...
