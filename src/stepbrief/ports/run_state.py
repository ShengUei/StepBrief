from contextlib import AbstractContextManager
from typing import Protocol

from stepbrief.domain.models.run import (
    ActiveRunPointer,
    InitialRunCommit,
    RunCommit,
    RunSnapshot,
    StoredOperation,
)
from stepbrief.domain.models.workflow import CanonicalPlan


class RunStatePort(Protocol):
    def load_active(self) -> ActiveRunPointer | None:
        ...

    def set_active(self, pointer: ActiveRunPointer) -> None:
        ...

    def clear_active(self, run_id: str) -> None:
        ...

    def create(self, commit: InitialRunCommit) -> RunSnapshot:
        ...

    def load(self, run_id: str) -> RunSnapshot:
        ...

    def load_plan(self, run_id: str) -> CanonicalPlan:
        ...

    def find_operation(self, operation_id: str) -> StoredOperation | None:
        ...

    def commit(self, previous_revision: int, commit: RunCommit) -> RunSnapshot:
        ...

    def locked(self) -> AbstractContextManager[None]:
        ...
