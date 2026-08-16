from pathlib import Path
import re
from typing import Any

import yaml

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib

from stepbrief.adapters.filesystem.structured_data import content_hash
from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.resources import (
    AgentRef,
    ResolvedAgent,
)


class ProjectNativeAgentAdapter:
    _SUPPORTED_PROVIDERS = {"codex": ".toml", "claude": ".md"}
    _SAFE_IDENTIFIER = re.compile(r"\A[a-zA-Z0-9][a-zA-Z0-9_-]*\Z")

    def __init__(self, project_root: Path, provider: str) -> None:
        self._project_root = project_root.resolve()
        if provider not in self._SUPPORTED_PROVIDERS:
            raise ValidationError(f"Unsupported agent provider: {provider}")
        self._provider = provider

    def resolve(self, ref: AgentRef, workflow_id: str) -> ResolvedAgent:
        self._validate_identifier(workflow_id, "Workflow id")
        self._validate_identifier(ref.agent_id, "Agent id")
        suffix = self._SUPPORTED_PROVIDERS[self._provider]
        path = (
            self._project_root
            / "agents"
            / self._provider
            / workflow_id
            / f"{ref.agent_id}{suffix}"
        )
        native = self._load_native(path, self._provider)
        return ResolvedAgent(
            agent_id=ref.agent_id,
            version=ref.version,
            host=self._provider,
            native_agent_name=str(native["name"]),
            model=str(native.get("model", "inherit")),
            description=str(native["description"]),
            instructions=str(native["instructions"]),
            content_hash=content_hash(path.read_text(encoding="utf-8")),
        )

    def resolve_variants(
        self,
        ref: AgentRef,
        workflow_id: str,
    ) -> tuple[ResolvedAgent, ...]:
        variants = []
        for provider, suffix in self._SUPPORTED_PROVIDERS.items():
            path = (
                self._project_root
                / "agents"
                / provider
                / workflow_id
                / f"{ref.agent_id}{suffix}"
            )
            if path.is_file():
                variants.append(
                    ProjectNativeAgentAdapter(self._project_root, provider).resolve(
                        ref, workflow_id
                    )
                )
        return tuple(variants)

    @classmethod
    def _validate_identifier(cls, value: str, label: str) -> None:
        if cls._SAFE_IDENTIFIER.fullmatch(value) is None:
            raise ValidationError(f"{label} is invalid: {value}")

    @staticmethod
    def _load_native(path: Path, host: str) -> dict[str, Any]:
        if not path.is_file():
            raise ValidationError(f"Native agent definition not found: {path.name}")
        if host == "codex":
            if path.suffix.lower() != ".toml":
                raise ValidationError("Codex custom agent definition must be TOML")
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            native = {
                "name": data.get("name"),
                "description": data.get("description"),
                "instructions": data.get("developer_instructions"),
                "model": data.get("model", "inherit"),
            }
        else:
            if path.suffix.lower() != ".md":
                raise ValidationError("Claude custom agent definition must be Markdown")
            text = path.read_text(encoding="utf-8")
            match = re.match(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", text, re.DOTALL)
            if match is None:
                raise ValidationError("Claude custom agent requires YAML frontmatter")
            metadata = yaml.safe_load(match.group(1))
            if not isinstance(metadata, dict):
                raise ValidationError("Claude custom agent frontmatter must be an object")
            native = {
                "name": metadata.get("name"),
                "description": metadata.get("description"),
                "instructions": match.group(2).strip(),
                "model": metadata.get("model", "inherit"),
            }
        required = ("name", "description", "instructions")
        if any(
            not isinstance(native.get(key), str) or not native[key].strip()
            for key in required
        ):
            raise ValidationError(
                "Native agent name, description, and instructions are required"
            )
        return native
