from __future__ import annotations

from dataclasses import replace
import json

import pytest

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.dictionary.parsing import ParserLimits, canonical_json, parse_structured

pytestmark=[pytest.mark.unit,pytest.mark.security]
LIMITS=ParserLimits(max_file_bytes=4096,max_total_bytes=8192,max_depth=16,max_nodes=100)


@pytest.mark.parametrize('payload,expected',[
    (b'{"a":[1,null,true],"b":"test"}',{'a':[1,None,True],'b':'test'}),
    (b'a: 1\nb: string\n',{'a':1,'b':'string'}),
    ('{"中文":"合成示例"}'.encode(),{'中文':'合成示例'}),
])
def test_supported_json_subset(payload,expected):
    assert parse_structured(payload,LIMITS)==expected


@pytest.mark.parametrize('payload,code',[
    (b'{"a":1,"a":2}',ErrorCode.DUPLICATE_KEY),
    (b'a: 1\na: 2\n',ErrorCode.DUPLICATE_KEY),
    (b'a: &x [1]\nb: *x',ErrorCode.YAML_ALIAS_FORBIDDEN),
    (b'a: !!python/object/apply:os.system ["echo forbidden"]',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'a: .nan',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'a: .inf',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'a: 2026-11-17',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'1: value',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'[]',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'null',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'\xff\xfe',ErrorCode.STRUCTURED_DATA_INVALID),
    (b'a: 1\n---\nb: 2',ErrorCode.STRUCTURED_DATA_INVALID),
])
def test_malformed_or_executable_documents_rejected(payload,code):
    with pytest.raises(PrivacyError) as error:parse_structured(payload,LIMITS)
    assert error.value.code==code


@pytest.mark.parametrize('payload,limits',[
    (b'a: '+b'x'*4096,LIMITS),
    (b'a: '+b'['*20+b'0'+b']'*20,LIMITS),
    (b'a: [1,2,3,4,5]',LIMITS.model_copy(update={'max_nodes':4})),
])
def test_resource_limits(payload,limits):
    with pytest.raises(PrivacyError) as error:parse_structured(payload,limits)
    assert error.value.code==ErrorCode.PARSER_LIMIT_EXCEEDED


@pytest.mark.parametrize('obj',[{'a':float('nan')},{'a':object()}])
def test_canonical_json_does_not_silently_stringify(obj):
    with pytest.raises(PrivacyError):canonical_json(obj)
