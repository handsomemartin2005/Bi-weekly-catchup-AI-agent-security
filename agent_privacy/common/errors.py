"""Closed public error codes; exception inputs and tracebacks never form CLI output."""
from __future__ import annotations

from enum import StrEnum
from uuid import UUID, uuid4


class ErrorCode(StrEnum):
    VERSION_INCOMPATIBLE = "VERSION_INCOMPATIBLE"
    REF_DENIED = "REF_DENIED"
    REF_EXPIRED = "REF_EXPIRED"
    INTEGRITY_MISMATCH = "INTEGRITY_MISMATCH"
    NORMALIZATION_FAILED = "NORMALIZATION_FAILED"
    FORMAT_UNSUPPORTED = "FORMAT_UNSUPPORTED"
    RULE_INVALID = "RULE_INVALID"
    VALIDATOR_UNRESOLVED = "VALIDATOR_UNRESOLVED"
    CONTRACT_MISMATCH = "CONTRACT_MISMATCH"
    CONTRACT_UNSUPPORTED = "CONTRACT_UNSUPPORTED"
    GRAPH_INVALID = "GRAPH_INVALID"
    GRAPH_UNMATCHED = "GRAPH_UNMATCHED"
    DEPENDENCY_UNKNOWN = "DEPENDENCY_UNKNOWN"
    TRANSFORM_INVALID = "TRANSFORM_INVALID"
    CHECKPOINT_UNSUPPORTED = "CHECKPOINT_UNSUPPORTED"
    REPLAY_DIVERGED = "REPLAY_DIVERGED"
    SANDBOX_SIDE_EFFECT_BLOCKED = "SANDBOX_SIDE_EFFECT_BLOCKED"
    ORACLE_UNAVAILABLE = "ORACLE_UNAVAILABLE"
    EVIDENCE_UNAVAILABLE = "EVIDENCE_UNAVAILABLE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    COST_UNCERTAIN = "COST_UNCERTAIN"
    NO_FEASIBLE_PLAN = "NO_FEASIBLE_PLAN"
    PLAN_INVALID = "PLAN_INVALID"
    SCHEMA_INVALID = "SCHEMA_INVALID"
    POLICY_DENIED = "POLICY_DENIED"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    RECOVERY_SCOPE_INVALID = "RECOVERY_SCOPE_INVALID"
    RECOVERY_TOKEN_INVALID = "RECOVERY_TOKEN_INVALID"
    UNPROTECTED_TOOL = "UNPROTECTED_TOOL"
    TIMEOUT = "TIMEOUT"
    SOURCE_PATH_INVALID = "SOURCE_PATH_INVALID"
    SOURCE_FILE_MISSING = "SOURCE_FILE_MISSING"
    SOURCE_LOCK_INVALID = "SOURCE_LOCK_INVALID"
    PARSER_LIMIT_EXCEEDED = "PARSER_LIMIT_EXCEEDED"
    STRUCTURED_DATA_INVALID = "STRUCTURED_DATA_INVALID"
    DUPLICATE_KEY = "DUPLICATE_KEY"
    YAML_ALIAS_FORBIDDEN = "YAML_ALIAS_FORBIDDEN"
    ID_SCOPE_CONFLICT = "ID_SCOPE_CONFLICT"
    ID_STORE_UNAVAILABLE = "ID_STORE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class PrivacyError(Exception):
    """Contains no input value, arbitrary message, path, reference or exception text."""

    def __init__(self, code: ErrorCode, *, trace_id: UUID | None = None) -> None:
        self.code = ErrorCode(code)
        self.trace_id = trace_id or uuid4()
        super().__init__(self.code.value)

    def public_dict(self) -> dict[str, str]:
        return {"code": self.code.value, "trace_id": str(self.trace_id)}

    def as_module_failure(self):
        from agent_privacy.schemas.models import ModuleFailure

        return ModuleFailure(code=self.code.value, retryability="UNKNOWN", evidence_ref=None, trace_id=self.trace_id)


def sanitized_error(error: Exception) -> dict[str, str]:
    return (error if isinstance(error, PrivacyError) else PrivacyError(ErrorCode.INTERNAL_ERROR)).public_dict()
