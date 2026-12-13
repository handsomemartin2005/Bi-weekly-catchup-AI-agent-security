"""Generate the reviewed JSON Schema from native models, without Markdown execution."""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator
from pydantic.json_schema import models_json_schema

from agent_privacy.common.versions import CONTRACT_SCHEMA_VERSION
from agent_privacy.schemas.registry import ENTRY_MODELS, contract_models


def build_contract_schema() -> dict:
    _, generated = models_json_schema(
        [(m, 'validation') for m in contract_models().values()],
        title='Agent Privacy Design Contracts',
    )
    schema = {
        '$schema':'https://json-schema.org/draft/2020-12/schema',
        '$id':'urn:agent-privacy:schema:' + CONTRACT_SCHEMA_VERSION,
        **generated,
        'oneOf':[{'$ref':'#/$defs/' + n} for n in ENTRY_MODELS],
    }
    Draft202012Validator.check_schema(schema)
    return schema


def write_contract_schema(output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(build_contract_schema(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
