"""Honest Phase 0 validator readiness: descriptions are not implementations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from agent_privacy.schemas.models import ValidatorRegistration, ValidatorResult


@dataclass(frozen=True)
class ValidatorReadiness:
    validator_id: str
    definition_available: bool
    implementation_available: Literal[False] = False
    candidate_status: Literal['CANDIDATE'] = 'CANDIDATE'
    validation_status: Literal['UNKNOWN'] = 'UNKNOWN'

    def unavailable_result(self) -> ValidatorResult:
        return ValidatorResult(
            validator_id=self.validator_id, implementation_version=None,
            status='UNAVAILABLE', reason_codes=['VALIDATOR_UNRESOLVED'],
        )


def validator_readiness(registration: ValidatorRegistration) -> ValidatorReadiness:
    """No callable import, dynamic eval, network lookup, or pretend PASS."""
    return ValidatorReadiness(
        validator_id=registration.validator_id,
        definition_available=registration.definition_file is not None,
    )
