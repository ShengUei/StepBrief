import argparse
import json
from pathlib import Path

from stepbrief.domain.models.skill_execution import SkillExecutionResult
from stepbrief.domain.models.skill_execution import SkillExecutionStatus
from stepbrief.skill_api import skill_execution_result_to_dict
from stepbrief.skill_api import start_workflow


PROVIDER = "claude"


def invoke(
    workflow: str,
    input_path: Path | None = None,
    request: str | None = None,
) -> SkillExecutionResult:
    input_data = {"request": request} if request is not None else None
    return start_workflow(
        workflow,
        input_path,
        provider=PROVIDER,
        input_data=input_data,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Start one StepBrief workflow step")
    parser.add_argument("workflow")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--input", type=Path, dest="input_path")
    inputs.add_argument("--request")
    arguments = parser.parse_args()
    result = invoke(arguments.workflow, arguments.input_path, arguments.request)
    print(json.dumps(skill_execution_result_to_dict(result), ensure_ascii=False))
    return 1 if result.status is SkillExecutionStatus.ERROR else 0


if __name__ == "__main__":
    raise SystemExit(main())
