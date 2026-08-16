from typing import Protocol

from stepbrief.domain.models.workflow import WorkflowDocument, WorkflowRef


class WorkflowRepositoryPort(Protocol):
    def load(self, ref: WorkflowRef) -> WorkflowDocument:
        ...

