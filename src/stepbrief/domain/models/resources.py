from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class AgentRef:
    agent_id: str
    version: str


@dataclass(frozen=True)
class SkillRef:
    skill_id: str
    version: str


@dataclass(frozen=True)
class ResolvedAgent:
    agent_id: str
    version: str
    host: str
    native_agent_name: str
    model: str
    description: str
    instructions: str
    content_hash: str


@dataclass(frozen=True)
class SkillFile:
    relative_path: str
    content: bytes
    content_hash: str


@dataclass(frozen=True)
class SkillDocument:
    skill_id: str
    version: str
    description: str
    instructions: str
    files: tuple[SkillFile, ...]
    content_hash: str
