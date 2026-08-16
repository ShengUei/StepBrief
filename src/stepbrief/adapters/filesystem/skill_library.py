from pathlib import Path
import re

from stepbrief.adapters.filesystem.structured_data import bytes_hash
from stepbrief.domain.errors import NotFoundError, ValidationError
from stepbrief.domain.models.resources import SkillDocument, SkillFile, SkillRef


class SkillLibraryAdapter:
    def __init__(self, skill_library_root: Path) -> None:
        self._root = skill_library_root.resolve()

    def resolve(
        self,
        refs: tuple[SkillRef, ...],
        namespace: str,
    ) -> tuple[SkillDocument, ...]:
        if not namespace or Path(namespace).name != namespace:
            raise ValidationError(f"Invalid skill namespace: {namespace!r}")
        return tuple(self._resolve_one(ref, namespace) for ref in refs)

    def _resolve_one(self, ref: SkillRef, namespace: str) -> SkillDocument:
        if not ref.skill_id or Path(ref.skill_id).name != ref.skill_id:
            raise ValidationError(f"Invalid skill identity: {ref.skill_id!r}")
        skill_root = (self._root / namespace / ref.skill_id).resolve()
        if not skill_root.is_relative_to(self._root):
            raise ValidationError("Skill path escapes the configured library")
        skill_path = skill_root / "SKILL.md"
        if not skill_path.is_file():
            raise NotFoundError(f"Skill not found: {ref.skill_id}")
        content = skill_path.read_bytes()
        text = content.decode("utf-8")
        match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", text, re.S)
        if not match:
            raise ValidationError(f"Skill frontmatter is invalid: {ref.skill_id}")
        metadata = {}
        for line in match.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                metadata[key.strip()] = value.strip().strip('"\'')
        version = metadata.get("version", "1.0")
        if metadata.get("name") != ref.skill_id or (ref.version and version != ref.version):
            raise ValidationError(f"Skill identity or version mismatch: {ref.skill_id}")
        files = tuple(
            SkillFile(
                relative_path=path.relative_to(skill_root).as_posix(),
                content=path.read_bytes(),
                content_hash=bytes_hash(path.read_bytes()),
            )
            for path in sorted(skill_root.rglob("*"))
            if path.is_file()
        )
        return SkillDocument(
            skill_id=ref.skill_id,
            version=version,
            description=metadata.get("description", ""),
            instructions=match.group(2).strip(),
            files=files,
            content_hash=bytes_hash(
                b"".join(file.content for file in files)
            ),
        )
