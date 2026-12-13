from __future__ import annotations

import ast
import copy
import hashlib
import json
import re

from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError
import pytest

from agent_privacy.common.errors import PrivacyError, ErrorCode
from agent_privacy.schemas import models
from agent_privacy.schemas.export import build_contract_schema
from agent_privacy.schemas.registry import contract_models, core_models
from agent_privacy.schemas.validation import validate_contract_json
from tests.conftest import CASES, ROOT

pytestmark=[pytest.mark.unit,pytest.mark.regression]


@pytest.mark.parametrize('case',CASES['positive'],ids=lambda c:c['model'])
def test_all_reviewed_models_json_roundtrip(case):
    model=contract_models()[case['model']]
    value=validate_contract_json(model,json.dumps(case['input']))
    assert json.loads(value.model_dump_json())==case['input']


@pytest.mark.parametrize('case',CASES['negative'],ids=lambda c:c['case'])
def test_reviewed_refusal_cases(case):
    model=contract_models()[case['model']]
    with pytest.raises(ValidationError):model.model_validate_json(json.dumps(case['input']))
    rejected=not Draft202012Validator(model.model_json_schema(),format_checker=FormatChecker()).is_valid(case['input'])
    assert rejected==case['json_schema_rejected']
    with pytest.raises(PrivacyError):validate_contract_json(model,json.dumps(case['input']))


@pytest.mark.parametrize('case',CASES['positive_regression'],ids=lambda c:c['case'])
def test_reviewed_positive_relations(case):
    validate_contract_json(contract_models()[case['model']],json.dumps(case['input']))


def test_native_schema_is_unchanged_from_reviewed_baseline():
    assert build_contract_schema()==json.loads((ROOT/'DATA_SCHEMA/agent_privacy.schema.json').read_text(encoding='utf-8'))
    assert len(core_models())==82
    assert len(contract_models())==97
    assert len(core_models())==82  # Generic specializations must not contaminate discovery.


def test_native_model_body_is_verbatim_blueprint():
    blueprint=re.search(r'```python\n(.*?)\n```',(ROOT/'DATA_SCHEMA/PYDANTIC_MODELS.md').read_text(encoding='utf-8'),re.S).group(1)
    native=(ROOT/'agent_privacy/schemas/models.py').read_text(encoding='utf-8').split('\n',1)[1].rstrip('\n')
    assert native==blueprint
    assert hashlib.sha256(blueprint.encode()).hexdigest()==CASES['design_blueprint_sha256']
    ast.parse(native)


def test_json_true_cannot_be_replaced_with_one():
    case=next(c for c in CASES['positive'] if c['model']=='ExperimentEpisode')
    value=copy.deepcopy(case['input']);value['mock_tools_only']=1
    with pytest.raises(PrivacyError) as error:validate_contract_json(models.ExperimentEpisode,json.dumps(value))
    assert error.value.code==ErrorCode.SCHEMA_INVALID


def test_contract_duplicate_keys_are_rejected():
    with pytest.raises(PrivacyError) as error:validate_contract_json(models.Span,'{"start":0,"start":1,"end":2}')
    assert error.value.code==ErrorCode.DUPLICATE_KEY


@pytest.mark.parametrize('value',['{"start":NaN,"end":2}','{"start":Infinity,"end":2}','not json'])
def test_contract_nonfinite_or_invalid_json_is_rejected(value):
    with pytest.raises(PrivacyError):validate_contract_json(models.Span,value)
