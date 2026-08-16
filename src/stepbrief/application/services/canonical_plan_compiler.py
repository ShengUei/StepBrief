from dataclasses import asdict

from stepbrief.adapters.filesystem.structured_data import content_hash
from stepbrief.domain.models.workflow import CanonicalPlan, WorkflowDocument


class CanonicalPlanCompiler:
    def compile(self, workflow: WorkflowDocument) -> CanonicalPlan:
        return CanonicalPlan(
            workflow_id=workflow.workflow_id,
            version=workflow.version,
            definition_hash=content_hash(asdict(workflow)),
            resource_hashes={},
            steps=workflow.steps,
            snapshots={},
        )
