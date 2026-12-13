"""Explicit compatibility checks, without defaulting missing evidence or versions."""
from __future__ import annotations

from collections.abc import Mapping

from agent_privacy.common.errors import ErrorCode, PrivacyError

CONTRACT_SCHEMA_VERSION = "1.0.0-design.2"
RULE_VERSION = "1.0.0"
ENGINEERING_VERSION = "0.2.0"
VERSION_FIELDS = (
    "schema_version", "rule_version", "contract_version", "graph_version",
    "model_version", "policy_version",
)


def validate_versions(actual: Mapping[str, str | None], expected: Mapping[str, str | None]) -> None:
    """Require explicit keys, including explicit null for inapplicable versions."""
    if any(k not in actual or k not in expected for k in VERSION_FIELDS):
        raise PrivacyError(ErrorCode.VERSION_INCOMPATIBLE)
    if actual["schema_version"] != CONTRACT_SCHEMA_VERSION:
        raise PrivacyError(ErrorCode.VERSION_INCOMPATIBLE)
    if any(actual[k] != expected[k] for k in VERSION_FIELDS):
        raise PrivacyError(ErrorCode.VERSION_INCOMPATIBLE)
