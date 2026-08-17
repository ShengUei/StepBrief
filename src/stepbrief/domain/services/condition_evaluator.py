from typing import Any, Mapping

from stepbrief.domain.models.run import RunSnapshot


OPERATORS = ("equals", "notEquals", "in", "exists")


def resolve_path(run: RunSnapshot, path: str) -> tuple[bool, Any]:
    """Resolve a `results.<...>` / `input.<...>` binding path against the run.
    Returns (found, value); found is False when any segment is missing."""
    if path.startswith("input."):
        return _lookup(run.workflow_input, path[len("input."):])
    if path.startswith("results."):
        return _lookup(run.validated_results, path[len("results."):])
    return (False, None)


def _lookup(value: Any, path: str) -> tuple[bool, Any]:
    current: Any = value
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return (False, None)
        current = current[part]
    return (True, current)


def is_satisfied(when: Mapping[str, Any], run: RunSnapshot) -> bool:
    """Evaluate a step's `when` condition. A step with no `when` always runs; a
    `when` whose field cannot be resolved evaluates to False (the step skips)."""
    if not when:
        return True
    field = when.get("field")
    if not isinstance(field, str):
        return False
    found, value = resolve_path(run, field)
    if "exists" in when:
        return found == bool(when["exists"])
    if not found:
        return False
    if "equals" in when:
        return value == when["equals"]
    if "notEquals" in when:
        return value != when["notEquals"]
    if "in" in when:
        options = when["in"]
        return isinstance(options, (list, tuple)) and value in options
    return False
