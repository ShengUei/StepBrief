from typing import Any, Mapping

from stepbrief.domain.errors import ValidationError
from stepbrief.domain.models.handoff import OutputSubmission, ValidationIssue
from stepbrief.domain.models.interaction import (
    InteractionRequest,
    InteractionResponse,
    ResponseStatus,
)


class ResponseValidator:
    def validate_envelope(
        self,
        request: InteractionRequest,
        submission: OutputSubmission,
    ) -> InteractionResponse:
        data = submission.content
        identity = {
            "requestId": request.request_id,
            "runId": request.run_id,
            "stepId": request.step_id,
            "attempt": request.attempt,
        }
        for field, expected in identity.items():
            if data.get(field) != expected:
                raise ValidationError(
                    f"Response {field} does not match the active request"
                )
        if data.get("schemaVersion") != request.schema_version:
            raise ValidationError("Unsupported response schemaVersion")
        try:
            status = ResponseStatus(str(data["status"]))
        except (KeyError, ValueError) as error:
            raise ValidationError("Response status is invalid") from error
        result = data.get("result")
        if not isinstance(result, dict):
            raise ValidationError("Response result must be an object")
        list_fields = {
            "subagentResults": "subagent_results",
            "userInteractions": "user_interactions",
            "artifacts": "artifacts",
            "memoryProposals": "memory_proposals",
            "errors": "errors",
        }
        converted: dict[str, tuple[Mapping[str, Any], ...]] = {}
        for source, destination in list_fields.items():
            value = data.get(source, [])
            if not isinstance(value, list) or any(
                not isinstance(item, dict) for item in value
            ):
                raise ValidationError(f"Response {source} must be a list of objects")
            converted[destination] = tuple(dict(item) for item in value)
        return InteractionResponse(
            schema_version=request.schema_version,
            request_id=request.request_id,
            run_id=request.run_id,
            step_id=request.step_id,
            attempt=request.attempt,
            status=status,
            result=dict(result),
            **converted,
        )

    def validate_result(
        self,
        request: InteractionRequest,
        response: InteractionResponse,
    ) -> tuple[ValidationIssue, ...]:
        if response.status is not ResponseStatus.COMPLETED:
            return ()
        issues: list[ValidationIssue] = []
        contract = request.output_contract
        required = contract.get("required", [])
        if isinstance(required, list):
            for key in required:
                if key not in response.result:
                    issues.append(
                        ValidationIssue(
                            code="REQUIRED_FIELD_MISSING",
                            message=f"Required result field is missing: {key}",
                            field=f"result.{key}",
                        )
                    )
        properties = contract.get("properties", {})
        if isinstance(properties, dict):
            for key, schema in properties.items():
                if key not in response.result or not isinstance(schema, dict):
                    continue
                expected = schema.get("type")
                if expected and not self._matches_type(response.result[key], expected):
                    issues.append(
                        ValidationIssue(
                            code="FIELD_TYPE_MISMATCH",
                            message=f"Result field {key} must be {expected}",
                            field=f"result.{key}",
                        )
                    )
                allowed = schema.get("enum")
                if isinstance(allowed, list) and response.result[key] not in allowed:
                    issues.append(
                        ValidationIssue(
                            code="FIELD_VALUE_NOT_ALLOWED",
                            message=f"Result field {key} must be one of {allowed}",
                            field=f"result.{key}",
                        )
                    )
        return tuple(issues)

    @staticmethod
    def _matches_type(value: Any, expected: str) -> bool:
        checks = {
            "object": lambda item: isinstance(item, dict),
            "array": lambda item: isinstance(item, list),
            "string": lambda item: isinstance(item, str),
            "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
            "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
            "boolean": lambda item: isinstance(item, bool),
            "null": lambda item: item is None,
        }
        return checks.get(expected, lambda item: True)(value)
