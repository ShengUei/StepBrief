from stepbrief.adapters.filesystem.manual_handoff import FilesystemManualHandoffAdapter
from stepbrief.adapters.filesystem.memory import JsonMemoryAdapter
from stepbrief.adapters.filesystem.resource_repository import ProjectNativeAgentAdapter
from stepbrief.adapters.filesystem.skill_library import SkillLibraryAdapter
from stepbrief.adapters.filesystem.workflow_repository import ProjectWorkflowRepository
from stepbrief.adapters.persistence.run_state import LocalRunStateAdapter
from stepbrief.application.skill_facade import WorkflowSkillFacade
from stepbrief.application.services.canonical_plan_compiler import CanonicalPlanCompiler
from stepbrief.application.services.audit_writer import AuditWriter
from stepbrief.application.services.context_builder import ContextBuilder
from stepbrief.application.services.memory_governance import MemoryGovernance
from stepbrief.application.services.resource_resolver import ResourceResolver
from stepbrief.application.services.response_target_builder import ResponseTargetBuilder
from stepbrief.application.services.response_validator import ResponseValidator
from stepbrief.application.services.workflow_loader import WorkflowLoader
from stepbrief.config import EnvironmentSettings
from stepbrief.constants import STATE_DIR_NAME
from stepbrief.domain.services.step_engine import StepEngine


def build_application(
    settings: EnvironmentSettings,
    provider: str,
) -> WorkflowSkillFacade:
    workspace = settings.workspace
    return WorkflowSkillFacade(
        workspace=workspace,
        workflow_loader=WorkflowLoader(ProjectWorkflowRepository(workspace)),
        plan_compiler=CanonicalPlanCompiler(),
        audit_writer=AuditWriter(),
        resources=ResourceResolver(
            ProjectNativeAgentAdapter(workspace, provider),
            SkillLibraryAdapter(workspace / "skills" / "domain-skills"),
        ),
        memory=MemoryGovernance(
            JsonMemoryAdapter(workspace / STATE_DIR_NAME / "memory" / "long-term")
        ),
        context_builder=ContextBuilder(settings.user_locale),
        target_builder=ResponseTargetBuilder(workspace),
        response_validator=ResponseValidator(),
        handoff=FilesystemManualHandoffAdapter(workspace),
        run_state=LocalRunStateAdapter(workspace / STATE_DIR_NAME),
        step_engine=StepEngine(),
    )
