"""Strict JSON wire validation before Pydantic local relations; no release authority."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import TypeVar

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError as SchemaValidationError
from pydantic import BaseModel, ValidationError

from agent_privacy.common.errors import ErrorCode, PrivacyError

T = TypeVar('T', bound=BaseModel)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PrivacyError(ErrorCode.DUPLICATE_KEY)
        result[key] = value
    return result


@lru_cache(maxsize=128)
def _validator(model: type[BaseModel]):
    return Draft202012Validator(model.model_json_schema(mode='validation'),format_checker=FormatChecker())


def validate_contract_json(model: type[T], payload: str | bytes) -> T:
    """Schema prevents JSON true/1 conflation; Pydantic adds reviewed local checks."""
    try:
        value = json.loads(payload,object_pairs_hook=_unique_object,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        _validator(model).validate(value)
        return model.model_validate_json(json.dumps(value,allow_nan=False))
    except PrivacyError:
        raise
    except (ValueError,TypeError,UnicodeError,ValidationError,SchemaValidationError,RecursionError):
        raise PrivacyError(ErrorCode.SCHEMA_INVALID) from None
