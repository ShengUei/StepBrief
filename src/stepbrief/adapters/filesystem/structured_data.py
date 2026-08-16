import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from stepbrief.domain.errors import NotFoundError, ValidationError


def load_mapping(path: Path) -> Mapping[str, Any]:
    if not path.is_file():
        raise NotFoundError(f"Resource not found: {path}")
    text = path.read_text(encoding="utf-8")
    try:
        if path.suffix.lower() == ".json":
            value = json.loads(text)
        else:
            try:
                import yaml
            except ImportError as error:
                raise ValidationError(
                    "PyYAML is required to read YAML resources"
                ) from error
            value = yaml.safe_load(text)
    except (json.JSONDecodeError, ValueError) as error:
        raise ValidationError(f"Invalid structured resource: {path}") from error
    if not isinstance(value, dict):
        raise ValidationError(f"Resource must contain an object: {path}")
    return value


def content_hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def bytes_hash(value: bytes) -> str:
    return f"sha256:{hashlib.sha256(value).hexdigest()}"


def find_resource(root: Path, identity: str) -> Path:
    if not identity or Path(identity).name != identity:
        raise ValidationError(f"Invalid resource identity: {identity!r}")
    for suffix in (".json", ".yaml", ".yml"):
        candidate = root / f"{identity}{suffix}"
        if candidate.is_file():
            return candidate
    raise NotFoundError(f"Resource not found: {identity}")
