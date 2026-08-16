from dataclasses import dataclass
import os
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class EnvironmentSettings:
    workspace: Path
    log_level: str
    user_locale: str


def normalize_locale(value: str) -> str:
    candidate = value.strip().split(".", 1)[0].split("@", 1)[0].replace("_", "-")
    if not candidate:
        return "en-US"
    parts = candidate.split("-")
    language = parts[0].lower()
    if language == "ch":
        language = "zh"
    normalized = [language]
    for part in parts[1:]:
        if len(part) == 4 and part.isalpha():
            normalized.append(part.title())
        elif len(part) in {2, 3} and part.isalnum():
            normalized.append(part.upper())
        else:
            normalized.append(part)
    return "-".join(normalized)


def load_environment(values: Mapping[str, str] | None = None) -> EnvironmentSettings:
    environment = dict(os.environ)
    env_path = Path.cwd() / ".env"
    if env_path.is_file():
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            environment.setdefault(key.strip(), value.strip().strip('"\''))
    if values is not None:
        environment.update(values)
    workspace = Path(environment.get("STEPBRIEF_WORKSPACE", ".")).resolve()
    return EnvironmentSettings(
        workspace=workspace,
        log_level=environment.get("STEPBRIEF_LOG_LEVEL", "INFO") or "INFO",
        user_locale=normalize_locale(
            environment.get("STEPBRIEF_USER_LOCALE", "en-US")
        ),
    )
