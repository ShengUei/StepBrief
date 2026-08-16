from pathlib import Path
import re

from stepbrief.constants import STATE_DIR_NAME
from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.handoff import ResponseTarget


class ResponseTargetBuilder:
    _SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace.resolve()

    def build(
        self,
        run_id: str,
        step_id: str,
        attempt: int,
        request_id: str,
    ) -> ResponseTarget:
        for field, value in (
            ("run_id", run_id),
            ("step_id", step_id),
            ("request_id", request_id),
        ):
            if not self._SAFE_ID.fullmatch(value):
                raise ValidationError(f"Invalid {field}: {value!r}")
        if attempt < 1:
            raise ValidationError("attempt must be at least 1")

        parent = (
            self._workspace
            / STATE_DIR_NAME
            / "memory"
            / "inbox"
            / run_id
            / step_id
            / str(attempt)
        )
        return ResponseTarget(
            schema_version="1.0",
            request_id=request_id,
            partial_path=parent / f"{request_id}.partial",
            final_path=parent / f"{request_id}.response.json",
        )
