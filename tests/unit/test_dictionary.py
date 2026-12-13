from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from pydantic import ValidationError

from agent_privacy.dictionary.loader import TAXONOMY

pytestmark=pytest.mark.unit


def test_complete_dictionary_loaded_with_fixed_taxonomy(dictionary_snapshot):
    s=dictionary_snapshot
    assert tuple((c.category_id,c.slug,c.name_en) for c in s.manifest.categories)==TAXONOMY
    assert sum(len(c.subcategories) for c in s.manifest.categories)==101
    assert len(s.regex_rules)==len(s.dictionary_rules)==len(s.context_rules)==101
    assert sum(not r.patterns for r in s.regex_rules.values())==66
    assert sum(not r.terms for r in s.dictionary_rules.values())==27
    assert s.source_files_verified==323 and s.yaml_files_parsed==318 and s.pattern_count==37
    assert len(s.cross_rules)==8 and len(s.validators)==11


def test_readiness_never_turns_missing_implementation_into_pass(dictionary_snapshot):
    s=dictionary_snapshot
    assert {k for k,v in s.validators.items() if not v.definition_available}=={'calendar_date_parse','valid_calendar_date','iban_country_length'}
    for readiness in s.validators.values():
        assert readiness.implementation_available is False
        assert readiness.validation_status=='UNKNOWN' and readiness.candidate_status=='CANDIDATE'
        result=readiness.unavailable_result()
        assert result.status=='UNAVAILABLE' and result.implementation_version is None


def test_source_snapshot_is_not_a_mutable_rule_dictionary(dictionary_snapshot):
    s=dictionary_snapshot;key=next(iter(s.regex_rules));rule=s.regex_rules[key]
    with pytest.raises(TypeError):s.regex_rules[key]=rule
    with pytest.raises(ValidationError):rule.enabled=False
    assert isinstance(rule.patterns,tuple)
    pipeline=s.pipeline;pipeline.stage_order.clear()
    assert len(s.pipeline.stage_order)==6


def test_policy_cases_are_preserved_not_falsely_executed(dictionary_snapshot):
    s=dictionary_snapshot
    assert len(s.policy_tests.cases)==6
    salary=next(c for c in s.policy_tests.cases if c.id=='T002')
    assert salary.expected==('C4.INCOME','C4.SALARY','C9.SALARY_EMPLOYMENT')
    assert s.report()['policy_cases_executed']==0
    assert s.report()['detection_pipeline_executed'] is False
    assert s.report()['runtime_release_available'] is False
    assert s.report()['status']=='PASS_WITH_LIMITATIONS'
