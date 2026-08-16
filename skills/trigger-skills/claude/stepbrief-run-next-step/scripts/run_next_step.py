import json

from stepbrief.domain.models.skill_execution import SkillExecutionResult
from stepbrief.domain.models.skill_execution import SkillExecutionStatus
from stepbrief.skill_api import run_next_step
from stepbrief.skill_api import skill_execution_result_to_dict


PROVIDER = "claude"


def invoke() -> SkillExecutionResult:
    return run_next_step(provider=PROVIDER)


def main() -> int:
    result = invoke()
    print(json.dumps(skill_execution_result_to_dict(result), ensure_ascii=False))
    return 1 if result.status is SkillExecutionStatus.ERROR else 0


if __name__ == "__main__":
    raise SystemExit(main())
