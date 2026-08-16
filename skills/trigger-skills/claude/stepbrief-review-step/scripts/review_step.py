import argparse
import json

from stepbrief.domain.models.skill_execution import SkillExecutionResult
from stepbrief.domain.models.skill_execution import SkillExecutionStatus
from stepbrief.skill_api import skill_execution_result_to_dict
from stepbrief.skill_api import submit_step_review


PROVIDER = "claude"


def invoke(decision: str, feedback: str | None) -> SkillExecutionResult:
    payload = {"comment": feedback} if feedback is not None else None
    return submit_step_review(
        provider=PROVIDER,
        decision=decision,
        feedback=payload,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Submit a human approve/reject decision for the awaiting StepBrief step"
    )
    parser.add_argument("decision", choices=["approve", "reject"])
    parser.add_argument("--feedback")
    arguments = parser.parse_args()
    result = invoke(arguments.decision, arguments.feedback)
    print(json.dumps(skill_execution_result_to_dict(result), ensure_ascii=False))
    return 1 if result.status is SkillExecutionStatus.ERROR else 0


if __name__ == "__main__":
    raise SystemExit(main())
