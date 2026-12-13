"""Typed, frozen views of the supplied M1 files; source bytes are never rewritten."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_privacy.schemas.models import Fingerprint
from agent_privacy.dictionary.parsing import ParserLimits

SourceCategory = Literal['C1','C2','C3','C4','C5','C6','C7','C8','C9']
Confidence = Literal['high','medium','low']


class SourceModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True, allow_inf_nan=False, hide_input_in_errors=True)


class ValidationConfig(SourceModel):
    config_version: Literal['0.1.0']
    parser_limits: ParserLimits
    rule_version: Literal['1.0.0']
    schema_version: Literal['1.0.0-design.2']
    composition_version: Literal['1.0.0-composition.1']


class LockedFile(SourceModel):
    path: str
    bytes: int = Field(ge=0)
    sha256: Fingerprint


class LockedArchive(SourceModel):
    archive_name: str
    archive_sha256: Fingerprint
    files: tuple[LockedFile, ...]


class SourceLock(SourceModel):
    lock_version: Literal['0.1.0']
    archives: tuple[LockedArchive, ...]


class CategoryPolicy(SourceModel):
    primary_categories_fixed: Literal[True]
    multi_label: Literal[True]
    unknown_preserved: Literal[True]
    sensitivity_is_separate_from_category: Literal[True]


class RuleFiles(SourceModel):
    regex: str
    dictionary: str
    context: str


class SubcategorySpec(SourceModel):
    subcategory_id: str
    slug: str
    name_zh: str
    region: str
    default_sensitivity: Confidence
    primary_method: Literal['format','dictionary','context']
    files: RuleFiles


class CategorySpec(SourceModel):
    category_id: SourceCategory
    slug: str
    name_en: str
    name_zh: str
    description: str
    subcategories: tuple[SubcategorySpec, ...]


class SourceManifest(SourceModel):
    version: Literal['1.0.0']
    schema_version: Literal['1.0']
    title: str
    language: tuple[str, ...]
    regions: tuple[str, ...]
    category_policy: CategoryPolicy
    engines: tuple[str, ...]
    categories: tuple[CategorySpec, ...]


class DetectionRules(SourceModel):
    regex_match_is_not_sensitivity_proof: Literal[True]
    dictionary_match_is_not_sensitivity_proof: Literal[True]
    personal_linkage_required_for_contextual_categories: Literal[True]
    multi_label_allowed: Literal[True]
    preserve_unknown_fields: Literal[True]
    do_not_store_plaintext_in_logs: Literal[True]


class ConfidencePolicy(SourceModel):
    high: str
    medium: str
    low: str


class SourcePolicy(SourceModel):
    version: Literal['1.0.0']
    pipeline: tuple[str, ...]
    statuses: tuple[str, ...]
    rules: DetectionRules
    priority_order: tuple[str, ...]
    confidence_policy: ConfidencePolicy
    fallback: Literal['UNKNOWN']


class ValidationSpec(SourceModel):
    validators: tuple[str, ...]
    format_match_is_not_identity_proof: Literal[True]


class RegexRule(SourceModel):
    rule_id: str
    category: SourceCategory
    subcategory: str
    language: tuple[str, ...]
    region: tuple[str, ...]
    description: str
    detection_mode: Literal['candidate_match']
    patterns: tuple[str, ...]
    validation: ValidationSpec
    priority: Confidence
    enabled: bool
    notes: tuple[str, ...]


class NormalizationSpec(SourceModel):
    casefold: bool
    unicode_nfkc: bool
    trim_whitespace: bool


class MatchingSpec(SourceModel):
    boundary_aware: bool
    exact_or_phrase: bool


class DictionaryRule(SourceModel):
    dictionary_id: str
    category: SourceCategory
    subcategory: str
    language: tuple[str, ...]
    region: tuple[str, ...]
    description: str
    terms: tuple[str, ...]
    normalization: NormalizationSpec
    matching: MatchingSpec
    enabled: bool
    notes: tuple[str, ...]


class ContextClause(SourceModel):
    rule_name: str
    trigger_terms: tuple[str, ...]
    positive_context: tuple[str, ...]
    negative_context: tuple[str, ...]
    decision: str
    confidence: Confidence
    reason: str


class DecisionPolicy(SourceModel):
    do_not_infer_from_keyword_alone: Literal[True]
    require_person_or_account_linkage: Literal[True]
    preserve_evidence_spans: Literal[True]
    allow_multi_label: Literal[True]


class ContextRule(SourceModel):
    rule_id: str
    category: SourceCategory
    subcategory: str
    description: str
    language: tuple[str, ...]
    region: tuple[str, ...]
    rules: tuple[ContextClause, ...]
    cross_category_links: tuple[str, ...]
    decision_policy: DecisionPolicy
    enabled: bool


class CrossClause(SourceModel):
    condition: str
    action: Literal['emit_multi_label_relation_candidate']
    confidence: Confidence


class CrossRule(SourceModel):
    rule_id: str
    name: str
    categories: tuple[SourceCategory, ...]
    description: str
    rules: tuple[CrossClause, ...]
    safeguards: tuple[str, ...]
    enabled: bool


class ValidatorDefinition(SourceModel):
    id: str
    applies_to: str
    algorithm: str
    note: str
    output: tuple[str, ...] | None = None


class ValidatorDocument(SourceModel):
    validators: tuple[ValidatorDefinition, ...]


class PolicyCase(SourceModel):
    id: str
    input: str = Field(repr=False)
    expected: tuple[str, ...]
    note: str


class PolicyTests(SourceModel):
    version: Literal['1.0.0']
    cases: tuple[PolicyCase, ...]


class BuildSummary(SourceModel):
    categories: int
    subcategories: int
    regex_files: int
    dictionary_files: int
    context_files: int
    cross_category_files: int
    validator_files: int
    total_files: int
