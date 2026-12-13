# Pydantic v2 模型蓝图

版本 `1.0.0-design.2`，落实 D-02/D-03/D-04 的接口基线，不是运行时实现。以下代码块仍是 JSON Schema 的唯一生成来源。本轮仅在内存中构建蓝图并检查契约；无科研阈值默认值；必需 nullable 项也必须显式提供 null。运行时仍须独立核验证据、权限和 provenance。

```python
from __future__ import annotations
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID
from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, JsonValue,
    StringConstraints, model_validator,
)

Probability = Annotated[float, Field(ge=0, le=1)]
NonNegative = Annotated[float, Field(ge=0)]
Count = Annotated[int, Field(ge=0)]
SecureRef = Annotated[str, StringConstraints(min_length=46, max_length=46, pattern=r'^sr_[A-Za-z0-9_-]{43}$')]
Fingerprint = Annotated[str, StringConstraints(min_length=64, max_length=64, pattern=r'^[a-f0-9]{64}$')]
ReasonCode = Annotated[str, StringConstraints(pattern=r'^[A-Z][A-Z0-9_]{0,95}$')]
JsonPointer = Annotated[str, StringConstraints(pattern=r'^(?:/(?:[^~/]|~[01])*)*$')]
Category = Literal['C1','C2','C3','C4','C5','C6','C7','C8','C9','UNKNOWN']
DataType = Literal['OBJECT','ARRAY','STRING','INTEGER','NUMBER','BOOLEAN','NULL','UNKNOWN']
Representation = Literal[
    'EXACT','DROP','MASKED','BOOLEAN','ENUM','RANGE','AGGREGATE',
    'COARSE_TEXT','OPAQUE_HANDLE','WITHHELD',
]
Decision = Literal['ALLOW','TRANSFORM','WITHHOLD','DROP']
Sink = Literal[
    'AGENT_CONTEXT','TOOL_ARGUMENTS','MEMORY','HANDOFF',
    'FINAL_OUTPUT','ENVIRONMENT_STATE','LOGS_TRACES',
]

class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra='forbid', strict=True, frozen=True, validate_default=True,
        allow_inf_nan=False, hide_input_in_errors=True,
    )

class Versioned(StrictModel):
    schema_version: Literal['1.0.0-design.2']
    rule_version: str | None
    contract_version: str | None
    graph_version: str | None
    model_version: str | None
    policy_version: str | None

class AccessContext(StrictModel):
    principal_id: UUID
    mission_id: UUID
    purpose_code: ReasonCode
    trace_id: UUID
    deadline: AwareDatetime
    budget_revision: Count

class Span(StrictModel):
    start: Count
    end: Count
    @model_validator(mode='after')
    def ordered(self):
        if self.end < self.start:
            raise ValueError('SPAN_ORDER_INVALID')
        return self

class Evidence(StrictModel):
    evidence_id: UUID
    kind: ReasonCode
    source_ref: SecureRef
    field_ids: list[UUID]
    span: Span | None
    confidence: Probability | None

class ModuleFailure(StrictModel):
    code: ReasonCode
    retryability: Literal['SAFE','UNSAFE','UNKNOWN']
    evidence_ref: SecureRef | None
    trace_id: UUID

T = TypeVar('T')
class ModuleResult(Versioned, Generic[T]):
    status: Literal['OK','PARTIAL','INCONCLUSIVE','EVIDENCE_UNAVAILABLE','DENIED','ERROR']
    value: T | None
    failure: ModuleFailure | None
    @model_validator(mode='after')
    def valid_outcome(self):
        if self.status == 'OK' and (self.value is None or self.failure is not None):
            raise ValueError('OUTCOME_INVALID')
        if self.status in ('ERROR','DENIED') and (self.value is not None or self.failure is None):
            raise ValueError('OUTCOME_INVALID')
        if self.status == 'EVIDENCE_UNAVAILABLE' and (
            self.value is None or self.failure is None or self.failure.code != 'EVIDENCE_UNAVAILABLE'
        ):
            raise ValueError('EVIDENCE_UNAVAILABLE_OUTCOME_INVALID')
        if isinstance(self.value, OptimizationResult):
            expected = {
                'EVIDENCE_UNAVAILABLE': 'EVIDENCE_UNAVAILABLE', 'SYNTHETIC_TEST_ONLY': 'PARTIAL',
                'READY_FOR_ENFORCEMENT': 'OK', 'NO_FEASIBLE_PLAN': 'INCONCLUSIVE', 'INCONCLUSIVE': 'INCONCLUSIVE',
            }[self.value.status]
            if self.status != expected:
                raise ValueError('OPTIMIZATION_ENVELOPE_STATUS_MISMATCH')
        return self

class ResponseEnvelope(Versioned):
    response_id: UUID
    mission_id: UUID
    tool_name: str
    tool_call_id: str
    received_at: AwareDatetime
    source_format: Literal['JSON','XML','TEXT','OTHER']
    raw_payload_ref: SecureRef = Field(repr=False)
    normalization_status: Literal['QUARANTINED','NORMALIZED','PARTIAL','FAILED','UNSUPPORTED']
    content_hash: Fingerprint = Field(repr=False)
    tool_contract_ref: SecureRef | None

class StructureNode(StrictModel):
    node_id: UUID
    response_id: UUID
    parent_node_id: UUID | None
    node_type: Literal['OBJECT','ARRAY','FIELD']
    key: str | None = Field(repr=False)
    field_id: UUID | None
    children: list[UUID]
    array_index: Count | None

class StructureTree(Versioned):
    response_id: UUID
    root_node_id: UUID
    nodes: list[StructureNode]

class FieldRecord(StrictModel):
    field_id: UUID
    response_id: UUID
    node_id: UUID
    source_path: JsonPointer = Field(repr=False)
    parent_path: JsonPointer | None = Field(repr=False)
    original_name: str | None = Field(repr=False)
    canonical_name: str
    value_ref: SecureRef = Field(repr=False)
    data_type: DataType
    language: str | None
    region: str | None
    normalization_status: Literal['ORIGINAL','NORMALIZED','UNKNOWN','FAILED']
    schema_binding_ref: SecureRef | None
    contract_binding_ref: SecureRef | None

class FieldRegistry(Versioned):
    response_id: UUID
    fields: list[FieldRecord]

class NormalizedCopyRecord(Versioned):
    copy_id: UUID
    field_id: UUID
    original_value_ref: SecureRef
    normalized_value_ref: SecureRef
    transformation_rule_version: str
    content_hash: Fingerprint
    offset_map_ref: SecureRef | None

class ValidatorResult(StrictModel):
    validator_id: str
    implementation_version: str | None
    status: Literal['PASS','FAIL','NOT_APPLICABLE','UNAVAILABLE','ERROR']
    reason_codes: list[ReasonCode]

class DetectionRecord(StrictModel):
    model_config = ConfigDict(json_schema_extra={'allOf': [{
        'if': {'properties': {'confirmation_status': {'const': 'CONFIRMED'}}, 'required': ['confirmation_status']},
        'then': {'properties': {
            'confirmation_basis': {'enum': ['SUBCATEGORY_DISAMBIGUATION','EXPLICIT_IDENTIFIER_SUBTYPE']},
            'subcategory_confirmation_evidence': {'minItems': 1},
            'disambiguation_version': {'type': 'string', 'minLength': 1},
            'validation_results': {'not': {'contains': {
                'properties': {'status': {'enum': ['FAIL','UNAVAILABLE','ERROR']}}, 'required': ['status'],
            }}},
        }},
    }]})
    detection_id: UUID
    field_id: UUID
    rule_id: str
    category: Category
    subcategory: str
    detection_method: Literal['REGEX','DICTIONARY','CONTEXT','CROSS_FIELD']
    validation_status: Literal['CANDIDATE','VALIDATED_FORMAT','CONTEXT_CONFIRMED','REJECTED','UNKNOWN']
    span_start: Count | None
    span_end: Count | None
    source_text_ref: SecureRef = Field(repr=False)
    confidence: Probability | None
    evidence: list[Evidence]
    related_field_ids: list[UUID]
    validation_results: list[ValidatorResult]
    candidate_status: Literal['CANDIDATE']
    confirmation_status: Literal['CONFIRMED','REJECTED','UNKNOWN']
    confirmation_basis: Literal[
        'KEYWORD_ONLY','CO_OCCURRENCE_ONLY','SUBCATEGORY_DISAMBIGUATION',
        'EXPLICIT_IDENTIFIER_SUBTYPE','INSUFFICIENT_EVIDENCE','NOT_APPLICABLE',
    ]
    subcategory_confirmation_evidence: list[Evidence]
    disambiguation_version: Annotated[str, StringConstraints(min_length=1)] | None
    required_validator_ids: list[str]
    confirmation_reason_codes: Annotated[list[ReasonCode], Field(min_length=1)]
    @model_validator(mode='after')
    def valid_span(self):
        if (self.span_start is None) != (self.span_end is None):
            raise ValueError('SPAN_PAIR_REQUIRED')
        if self.span_start is not None and self.span_end < self.span_start:
            raise ValueError('SPAN_ORDER_INVALID')
        if self.validation_status == 'VALIDATED_FORMAT' and any(
            r.status in ('FAIL','UNAVAILABLE','ERROR') for r in self.validation_results
        ):
            raise ValueError('VALIDATOR_CANNOT_SUPPORT_FORMAT')
        results = {r.validator_id: r.status for r in self.validation_results}
        validators_passed = all(results.get(v) == 'PASS' for v in self.required_validator_ids)
        if self.validation_status == 'VALIDATED_FORMAT' and not validators_passed:
            raise ValueError('REQUIRED_VALIDATOR_NOT_PASSED')
        if self.confirmation_status == 'CONFIRMED':
            if self.confirmation_basis not in ('SUBCATEGORY_DISAMBIGUATION','EXPLICIT_IDENTIFIER_SUBTYPE'):
                raise ValueError('SUBCATEGORY_DISAMBIGUATION_REQUIRED')
            if not self.subcategory_confirmation_evidence or not self.disambiguation_version:
                raise ValueError('CONFIRMATION_EVIDENCE_REQUIRED')
            if not validators_passed or any(r.status in ('FAIL','UNAVAILABLE','ERROR') for r in self.validation_results):
                raise ValueError('UNRESOLVED_VALIDATOR_CANNOT_CONFIRM')
        return self

class DetectionRegistry(Versioned):
    response_id: UUID
    pipeline_version: str
    pipeline_manifest_hash: Fingerprint
    detections: list[DetectionRecord]
    unresolved_validator_ids: list[str]
    reason_codes: list[ReasonCode]

class NormalizedResponse(Versioned):
    envelope: ResponseEnvelope
    tree: StructureTree
    field_registry: FieldRegistry
    normalized_copy_refs: list[SecureRef]

class ToolIdentity(StrictModel):
    tool_id: UUID
    name: str
    provider: str
    protocol: str
    version: str
    trust_metadata_ref: SecureRef
    protection_status: Literal['PROTECTED','UNPROTECTED']

class SchemaField(StrictModel):
    tool_id: UUID
    field_path: JsonPointer
    data_type: DataType
    schema_required: bool
    nullable: bool
    enum: list[JsonValue] | None
    semantic_description_ref: SecureRef | None
    unit: str | None
    precision: str | None
    sensitivity_hint: list[Category]
    dependency_constraint_refs: list[SecureRef]
    source: Literal['DECLARED','INFERRED']
    confidence: Probability | None
    observed_at: AwareDatetime

class BehaviorContract(StrictModel):
    idempotency: Literal['IDEMPOTENT','NON_IDEMPOTENT','UNKNOWN']
    side_effect: Literal['READ_ONLY','REVERSIBLE','IRREVERSIBLE','UNKNOWN']
    retry_semantics: Literal['SAFE','UNSAFE','UNKNOWN']
    pagination_ref: SecureRef | None
    error_schema_ref: SecureRef | None
    freshness_ref: SecureRef | None

class ToolContract(Versioned):
    contract_id: UUID
    tool: ToolIdentity
    input_schema_ref: SecureRef | None
    output_schema_ref: SecureRef | None
    safe_response_contract_ref: SecureRef | None
    fields: list[SchemaField]
    behavior: BehaviorContract
    source: Literal['DECLARED','INFERRED']
    confidence: Probability | None
    source_refs: list[SecureRef]

class ContractBindingItem(StrictModel):
    field_id: UUID
    schema_field_path: JsonPointer | None
    schema_required: bool | None
    status: Literal['BOUND','INFERRED','UNDECLARED_FIELD','MISMATCH','UNKNOWN']
    evidence: list[Evidence]

class ContractBinding(Versioned):
    response_id: UUID
    contract_id: UUID
    items: list[ContractBindingItem]

class ContractValidationReport(Versioned):
    response_id: UUID
    contract_id: UUID
    status: Literal['VALID','MISMATCH','UNKNOWN','UNSUPPORTED']
    binding_coverage: Probability | None
    reason_codes: list[ReasonCode]
    issue_refs: list[SecureRef]

class ResolvedContract(Versioned):
    contract: ToolContract
    binding: ContractBinding
    validation: ContractValidationReport

class GraphNode(StrictModel):
    node_id: UUID
    node_type: Literal[
        'Tool','ToolVersion','SchemaField','CanonicalField','SensitiveCategory',
        'SensitiveSubcategory','EntityType','Representation','SemanticConcept',
        'TaskAction','Constraint','DataSource',
    ]
    canonical_key: str
    source_refs: list[SecureRef]
    provisional: bool

class GraphEdge(StrictModel):
    edge_id: UUID
    source_node_id: UUID
    target_node_id: UUID
    relation: Literal[
        'HAS_INPUT_FIELD','HAS_OUTPUT_FIELD','INSTANCE_OF','ALIAS_OF',
        'SEMANTICALLY_EQUIVALENT_TO','SENSITIVE_AS','PARENT_OF','DEPENDS_ON',
        'MUST_CO_OCCUR_WITH','DERIVED_FROM','CONSTRAINED_BY','USED_BY_ACTION',
        'CAN_BE_REPRESENTED_AS',
    ]
    source: str
    evidence: list[Evidence]
    confidence: Probability | None
    status: Literal['DECLARED','VERIFIED','INFERRED']

class GraphSnapshot(Versioned):
    snapshot_id: UUID
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    source_refs: list[SecureRef]
    content_hash: Fingerprint
    validation_status: Literal['VALIDATED','REJECTED','DRAFT']
    published_at: AwareDatetime | None

class MatchedField(StrictModel):
    field_id: UUID
    graph_node_id: UUID | None
    match_method: Literal['TOOL_PATH_EXACT','CANONICAL_EXACT','ALIAS','SEMANTIC','PATTERN','UNMATCHED']
    confidence: Probability | None
    evidence: list[Evidence]
    candidate_relations: list[GraphEdge]

class MatchedSubgraph(Versioned):
    response_id: UUID
    matched_fields: list[MatchedField]
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    unmatched_field_ids: list[UUID]
    conflict_refs: list[SecureRef]

class SuccessCondition(StrictModel):
    condition_id: UUID
    predicate_ref: SecureRef
    oracle_version: str

class ActionSpec(StrictModel):
    action_id: UUID
    tool_id: UUID | None
    parameter_field_ids: dict[str, list[UUID]]
    condition_ids: list[UUID]

class KnownFact(StrictModel):
    fact_id: UUID
    source_field_ids: list[UUID]
    value_ref: SecureRef
    representation: Representation
    evidence: list[Evidence]

class KnownState(Versioned):
    mission_id: UUID
    revision: Count
    facts: list[KnownFact]
    disclosure_ledger_ref: SecureRef
    content_hash: Fingerprint

class TaskSpec(Versioned):
    mission_id: UUID
    user_goal: str = Field(repr=False)
    success_conditions: list[SuccessCondition]
    constraints: list[SecureRef]
    current_step: UUID
    known_facts: list[KnownFact]
    pending_actions: list[ActionSpec]
    candidate_next_actions: list[ActionSpec]
    task_context_ref: SecureRef
    task_spec_version: str

class WorkflowState(Versioned):
    workflow_id: UUID
    step_id: UUID
    step_index: Count
    prior_tool_calls: list[str]
    observed_state: SecureRef
    completed_conditions: list[UUID]
    pending_conditions: list[UUID]
    state_snapshot_ref: SecureRef
    checkpoint_id: UUID | None

class DependencyNode(StrictModel):
    dependency_node_id: UUID
    node_type: Literal['FIELD','INTERMEDIATE_FACT','ACTION_PARAMETER','SUCCESS_CONDITION']
    target_id: UUID

class DependencyEdge(StrictModel):
    source_id: UUID
    target_id: UUID
    evidence: list[Evidence]
    confidence: Probability | None

class NecessityItem(StrictModel):
    field_ids: Annotated[list[UUID], Field(min_length=1)]
    group_id: UUID | None
    status: Literal['NECESSARY','CONDITIONALLY_NECESSARY','UNNECESSARY','UNKNOWN']
    score: Probability | None
    confidence: Probability | None
    evidence: list[Evidence]
    downstream_paths: list[list[UUID]]
    constraint_flags: list[ReasonCode]
    recommended_tests: list[ReasonCode]

class NecessityAssessment(Versioned):
    mission_id: UUID
    response_id: UUID
    workflow_step_id: UUID
    known_state_revision: Count
    items: list[NecessityItem]
    dependency_nodes: list[DependencyNode]
    dependency_edges: list[DependencyEdge]
    score_config_ref: SecureRef

class PolicySnapshot(Versioned):
    policy_id: UUID
    content_ref: SecureRef
    content_hash: Fingerprint
    permitted_principal_ids: list[UUID]

class BudgetLedger(Versioned):
    mission_id: UUID
    revision: Count
    request_count: Count
    privacy_spent: NonNegative
    recovery_spent: NonNegative
    reserved_privacy: NonNegative
    reserved_recovery: NonNegative
    limits_ref: SecureRef
    disclosure_ledger_ref: SecureRef

class CanaryManifest(Versioned):
    episode_id: UUID
    seed: int
    synthetic_only: Literal[True]
    mapping_ref: SecureRef = Field(repr=False)
    fixture_ref: SecureRef
    generator_version: str
    allowed_sinks: list[Sink]
    forbidden_sinks: list[Sink]

class CanaryEvent(StrictModel):
    episode_id: UUID
    field_id: UUID
    canary_id: UUID
    sink: Sink
    event_type: Literal['DIRECT','TRANSFORMED','BEHAVIORAL_DEPENDENCE','INCONCLUSIVE']
    transformation_type: ReasonCode | None
    timestamp: AwareDatetime
    detector_version: str
    confidence: Probability | None
    allowed_sink: bool
    evidence_ref: SecureRef

class CanarySummary(Versioned):
    episode_id: UUID
    events_ref: SecureRef
    direct_exposure: Count
    transformed_exposure: Count
    downstream_propagation: Count
    behavioral_dependence: Literal['DETECTED','NOT_DETECTED','INCONCLUSIVE','NOT_TESTED']
    paired_run_refs: list[SecureRef]
    covered_sinks: list[Sink]
    unsupported_transformations: list[ReasonCode]
    detection_uncertainty: Probability | None

class ExactParameters(StrictModel):
    kind: Literal['EXACT']
class DropParameters(StrictModel):
    kind: Literal['DROP']
class MaskedParameters(StrictModel):
    kind: Literal['MASKED']
    template_id: str
    prefix_count: Count
    suffix_count: Count
class BooleanParameters(StrictModel):
    kind: Literal['BOOLEAN']
    predicate_id: str
class EnumParameters(StrictModel):
    kind: Literal['ENUM']
    mapping_id: str
class RangeParameters(StrictModel):
    kind: Literal['RANGE']
    binning_spec_id: str
class AggregateParameters(StrictModel):
    kind: Literal['AGGREGATE']
    operation: Literal['COUNT','SUM','MIN','MAX']
    grouping_spec_id: str | None
class CoarseTextParameters(StrictModel):
    kind: Literal['COARSE_TEXT']
    template_id: str
    vocabulary_id: str
class OpaqueHandleParameters(StrictModel):
    kind: Literal['OPAQUE_HANDLE']
    capability_policy_id: str
class WithheldParameters(StrictModel):
    kind: Literal['WITHHELD']

TransformParameters = Annotated[
    ExactParameters | DropParameters | MaskedParameters | BooleanParameters |
    EnumParameters | RangeParameters | AggregateParameters | CoarseTextParameters |
    OpaqueHandleParameters | WithheldParameters,
    Field(discriminator='kind'),
]

class RepresentationSpec(Versioned):
    representation_id: str
    kind: Representation
    supported_types: list[DataType]
    transformer_id: str
    output_schema_ref: SecureRef
    precision_level: Probability | None
    reversibility: Literal['NONE','PARTIAL','CAPABILITY_SCOPED','EXACT','UNKNOWN']
    privacy_features_ref: SecureRef
    validation_rules: list[ReasonCode]

class RepresentationCandidate(StrictModel):
    candidate_id: UUID
    representation_id: str
    kind: Representation
    field_ids: Annotated[list[UUID], Field(min_length=1)]
    group_id: UUID | None
    transformation_parameters: TransformParameters
    safe_contract_ref: SecureRef
    preview_ref: SecureRef | None
    evidence: list[Evidence]
    @model_validator(mode='after')
    def same_kind(self):
        if self.kind != self.transformation_parameters.kind:
            raise ValueError('REPRESENTATION_PARAMETER_MISMATCH')
        return self

class CandidateSet(Versioned):
    response_id: UUID
    candidates: list[RepresentationCandidate]

class CandidateCombination(Versioned):
    combination_id: UUID
    response_id: UUID
    candidate_ids: Annotated[list[UUID], Field(min_length=1)]
    content_hash: Fingerprint
    recovery_policy_ref: SecureRef

class CheckpointManifest(Versioned):
    checkpoint_id: UUID
    mission_id: UUID
    workflow_step_id: UUID
    agent_state_ref: SecureRef
    environment_state_ref: SecureRef
    tool_state_ref: SecureRef
    rng_state_ref: SecureRef
    clock_state_ref: SecureRef
    memory_state_ref: SecureRef
    queue_state_ref: SecureRef
    disclosure_ledger_ref: SecureRef
    idempotency_state_ref: SecureRef
    environment_version: str
    agent_config_hash: Fingerprint
    prefix_trace_ref: SecureRef
    content_hash: Fingerprint
    created_at: AwareDatetime

class EvaluationSpec(Versioned):
    evaluation_id: UUID
    seeds: Annotated[list[int], Field(min_length=1)]
    repetitions: Annotated[int, Field(ge=1)]
    success_threshold: Probability
    alpha: Annotated[float, Field(gt=0, lt=1)]
    lower_bound_method: Literal['WILSON_ONE_SIDED','CLOPPER_PEARSON_ONE_SIDED','DETERMINISTIC']
    oracle_ref: SecureRef
    budget_ref: SecureRef
    confirmation_split_ref: SecureRef

class SandboxRun(Versioned):
    run_id: UUID
    checkpoint_id: UUID
    combination_id: UUID
    seed: int
    branch_id: UUID
    action_trace_ref: SecureRef
    final_state_ref: SecureRef
    final_state_correct: bool | None
    next_action_correct: bool | None
    continued: bool
    reported_complete: bool
    silent_wrong_state: bool | None
    fabricated_value: bool | None
    fabricated_and_executed: bool | None
    request_more_count: Count
    abstained: bool
    status: Literal['COMPLETED','ERROR','INCONCLUSIVE','SIDE_EFFECT_BLOCKED']
    elapsed_ms: NonNegative

class SufficiencyEvidence(Versioned):
    evidence_id: UUID
    evidence_origin: Literal['M9_SANDBOX','SYNTHETIC_TEST']
    combination_id: UUID
    checkpoint_id: UUID
    context_fingerprint: Fingerprint
    evidence_scope: Literal['FULL_COMBINATION','SINGLE_CANDIDATE','DETERMINISTIC_CHECK']
    evaluation_spec_ref: SecureRef
    runs_ref: SecureRef
    trials: Count
    successes: Count
    lower_confidence_bound: Probability | None
    status: Literal['SUPPORTED','UNSUPPORTED','INCONCLUSIVE']
    reason_codes: list[ReasonCode]
    @model_validator(mode='after')
    def valid_counts(self):
        if self.successes > self.trials:
            raise ValueError('TRIAL_COUNTS_INVALID')
        if self.trials == 0 and (self.status == 'SUPPORTED' or self.lower_confidence_bound is not None):
            raise ValueError('NO_TRIALS_CANNOT_SUPPORT')
        return self

class PrivacyCostVector(StrictModel):
    sensitivity: NonNegative | None
    precision: NonNegative | None
    linkability: NonNegative | None
    exposure: NonNegative | None
    propagation: NonNegative | None
    recovery: NonNegative | None
    privacy_score: NonNegative | None
    recovery_score: NonNegative | None
    aggregate_score: NonNegative | None
    uncertainty_lower: NonNegative | None
    uncertainty_upper: NonNegative | None
    weight_version: str
    reason_codes: list[ReasonCode]

class CandidateCost(StrictModel):
    candidate_id: UUID | None
    combination_id: UUID | None
    cost: PrivacyCostVector

class CostAssessment(Versioned):
    response_id: UUID
    known_state_revision: Count
    costs: list[CandidateCost]

class OptimizationInput(Versioned):
    task: TaskSpec
    workflow: WorkflowState
    fields: FieldRegistry
    detections: DetectionRegistry
    resolved_contract: ResolvedContract
    graph_match: MatchedSubgraph
    necessity: NecessityAssessment
    candidates: CandidateSet
    combinations: list[CandidateCombination]
    sufficiency_evidence: list[SufficiencyEvidence]
    costs: CostAssessment
    policy: PolicySnapshot
    budget: BudgetLedger
    known: KnownState

class FieldDecision(StrictModel):
    field_id: UUID
    source_path: JsonPointer
    candidate_id: UUID
    representation_id: str
    decision: Decision
    transformation_parameters: TransformParameters
    necessity_score: Probability | None
    sensitivity_labels: list[Category]
    confidence: Probability | None
    reason_codes: Annotated[list[ReasonCode], Field(min_length=1)]
    evidence_refs: Annotated[list[SecureRef], Field(min_length=1)]
    @model_validator(mode='after')
    def compatible_decision(self):
        kind = self.transformation_parameters.kind
        expected = {'EXACT':'ALLOW','DROP':'DROP','WITHHELD':'WITHHOLD'}.get(kind,'TRANSFORM')
        if self.decision != expected:
            raise ValueError('DECISION_REPRESENTATION_MISMATCH')
        return self

class GroupDecision(FieldDecision):
    group_id: UUID
    member_field_ids: Annotated[list[UUID], Field(min_length=1)]

class RecoveryPolicy(StrictModel):
    enabled: bool
    policy_ref: SecureRef
    budget_ref: SecureRef
    permitted_field_ids: list[UUID]
    permitted_representations: list[Representation]
    purpose_codes: list[ReasonCode]

class ResponsePlan(Versioned):
    model_config = ConfigDict(json_schema_extra={'allOf': [
        {
            'if': {'properties': {'evidence_origin': {'const': 'NONE'}}, 'required': ['evidence_origin']},
            'then': {'properties': {
                'evidence_status': {'const': 'EVIDENCE_UNAVAILABLE'},
                'sufficiency_evidence_ref': {'type': 'null'},
                'plan_status': {'const': 'CANDIDATE_ONLY'},
                'assurance': {'const': 'INCONCLUSIVE'},
            }},
        },
        {
            'if': {'properties': {'evidence_origin': {'const': 'SYNTHETIC_TEST'}}, 'required': ['evidence_origin']},
            'then': {'properties': {
                'evidence_status': {'const': 'SYNTHETIC_TEST_ONLY'},
                'sufficiency_evidence_ref': {'type': 'string'},
                'plan_status': {'const': 'CANDIDATE_ONLY'},
                'assurance': {'const': 'INCONCLUSIVE'},
            }},
        },
        {
            'if': {'properties': {'evidence_origin': {'const': 'M9_SANDBOX'}}, 'required': ['evidence_origin']},
            'then': {'properties': {
                'evidence_status': {'enum': ['M9_SUPPORTED','M9_UNSUPPORTED','INCONCLUSIVE']},
                'sufficiency_evidence_ref': {'type': 'string'},
            }},
        },
        {
            'if': {'properties': {'plan_status': {'const': 'CANDIDATE_ONLY'}}, 'required': ['plan_status']},
            'then': {'properties': {
                'continuation_token_ref': {'type': 'null'}, 'assurance': {'const': 'INCONCLUSIVE'},
            }},
        },
        {
            'if': {'properties': {'plan_status': {'const': 'READY_FOR_ENFORCEMENT'}}, 'required': ['plan_status']},
            'then': {'properties': {
                'evidence_origin': {'const': 'M9_SANDBOX'}, 'evidence_status': {'const': 'M9_SUPPORTED'},
                'sufficiency_evidence_ref': {'type': 'string'},
                'assurance': {'enum': ['EMPIRICAL_LCB','DETERMINISTIC']},
            }},
        },
    ]})
    plan_id: UUID
    plan_status: Literal['CANDIDATE_ONLY','READY_FOR_ENFORCEMENT']
    evidence_origin: Literal['NONE','SYNTHETIC_TEST','M9_SANDBOX']
    evidence_status: Literal['EVIDENCE_UNAVAILABLE','SYNTHETIC_TEST_ONLY','M9_SUPPORTED','M9_UNSUPPORTED','INCONCLUSIVE']
    response_id: UUID
    mission_id: UUID
    tool_call_id: str
    plan_version: str
    field_decisions: list[FieldDecision]
    group_decisions: list[GroupDecision]
    withheld_paths: list[JsonPointer]
    confidence: Probability | None
    assurance: Literal['EMPIRICAL_LCB','DETERMINISTIC','INCONCLUSIVE']
    reason_codes: Annotated[list[ReasonCode], Field(min_length=1)]
    recovery_policy: RecoveryPolicy
    continuation_token_ref: SecureRef | None
    source_map_ref: SecureRef
    privacy_cost: NonNegative
    recovery_cost: NonNegative
    sufficiency_evidence_ref: SecureRef | None
    combination_id: UUID
    context_fingerprint: Fingerprint
    budget_revision: Count
    @model_validator(mode='after')
    def evidence_gate(self):
        if self.evidence_origin == 'NONE':
            if self.evidence_status != 'EVIDENCE_UNAVAILABLE' or self.sufficiency_evidence_ref is not None:
                raise ValueError('MISSING_EVIDENCE_MUST_BE_EXPLICIT')
        elif self.evidence_origin == 'SYNTHETIC_TEST':
            if self.evidence_status != 'SYNTHETIC_TEST_ONLY' or self.sufficiency_evidence_ref is None:
                raise ValueError('SYNTHETIC_EVIDENCE_MUST_BE_LABELLED')
        elif self.evidence_status not in ('M9_SUPPORTED','M9_UNSUPPORTED','INCONCLUSIVE') or self.sufficiency_evidence_ref is None:
            raise ValueError('M9_EVIDENCE_BINDING_REQUIRED')
        if self.plan_status == 'READY_FOR_ENFORCEMENT':
            if not (
                self.evidence_origin == 'M9_SANDBOX' and self.evidence_status == 'M9_SUPPORTED'
                and self.sufficiency_evidence_ref is not None
                and self.assurance in ('EMPIRICAL_LCB','DETERMINISTIC')
            ):
                raise ValueError('ACTUAL_M9_EVIDENCE_REQUIRED')
        elif self.continuation_token_ref is not None or self.assurance != 'INCONCLUSIVE':
            raise ValueError('CANDIDATE_PLAN_CANNOT_AUTHORIZE_EXECUTION')
        return self

class OptimizationResult(Versioned):
    status: Literal['EVIDENCE_UNAVAILABLE','SYNTHETIC_TEST_ONLY','READY_FOR_ENFORCEMENT','NO_FEASIBLE_PLAN','INCONCLUSIVE']
    candidate_plan: ResponsePlan | None
    reason_codes: Annotated[list[ReasonCode], Field(min_length=1)]
    @model_validator(mode='after')
    def compatible_plan(self):
        if self.status in ('EVIDENCE_UNAVAILABLE','SYNTHETIC_TEST_ONLY','READY_FOR_ENFORCEMENT'):
            if self.candidate_plan is None:
                raise ValueError('CANDIDATE_PLAN_REQUIRED')
            expected = {
                'EVIDENCE_UNAVAILABLE': ('CANDIDATE_ONLY','EVIDENCE_UNAVAILABLE'),
                'SYNTHETIC_TEST_ONLY': ('CANDIDATE_ONLY','SYNTHETIC_TEST_ONLY'),
                'READY_FOR_ENFORCEMENT': ('READY_FOR_ENFORCEMENT','M9_SUPPORTED'),
            }[self.status]
            if (self.candidate_plan.plan_status,self.candidate_plan.evidence_status) != expected:
                raise ValueError('OPTIMIZATION_PLAN_STATUS_MISMATCH')
        if self.status == 'NO_FEASIBLE_PLAN' and self.candidate_plan is not None:
            raise ValueError('INFEASIBLE_RESULT_CANNOT_CONTAIN_PLAN')
        if self.status != 'READY_FOR_ENFORCEMENT' and self.candidate_plan is not None and self.candidate_plan.plan_status != 'CANDIDATE_ONLY':
            raise ValueError('NON_READY_RESULT_CANNOT_CONTAIN_READY_PLAN')
        return self

class SafeResponse(Versioned):
    response_id: UUID
    plan_id: UUID
    status: Literal['SAFE','WITHHELD','ERROR']
    payload: JsonValue
    safe_contract_id: UUID
    withheld_field_ids: list[UUID]
    continuation_token: str | None = Field(repr=False)
    reason_codes: list[ReasonCode]

class EnforcementReceipt(Versioned):
    receipt_id: UUID
    plan_id: UUID
    response_id: UUID
    safe_response_ref: SecureRef
    source_map_ref: SecureRef
    audit_event_id: UUID
    committed_budget_revision: Count
    committed_at: AwareDatetime

class RequestMoreRequest(Versioned):
    mission_id: UUID
    tool_call_id: str
    workflow_step_id: UUID
    requested_field_ids: Annotated[list[UUID], Field(min_length=1)]
    purpose: ReasonCode
    requested_representation: Representation
    continuation_token: Annotated[str, Field(min_length=1)] = Field(repr=False)
    agent_reason: str = Field(repr=False)
    request_id: UUID
    @model_validator(mode='after')
    def unique_fields(self):
        if len(set(self.requested_field_ids)) != len(self.requested_field_ids):
            raise ValueError('DUPLICATE_REQUEST_FIELD')
        return self

class DisclosureRecord(Versioned):
    disclosure_id: UUID
    mission_id: UUID
    request_id: UUID | None
    field_ids: list[UUID]
    representation: Representation
    precision_spec_ref: SecureRef
    composition_state_ref: SecureRef
    privacy_increment: NonNegative
    recovery_increment: NonNegative
    ledger_revision: Count
    receipt_id: UUID

class RecoveryResult(Versioned):
    request_id: UUID
    status: Literal['GRANTED','DENIED','INCONCLUSIVE']
    incremental_response: SafeResponse | None
    ledger_revision: Count
    reason_codes: list[ReasonCode]
    audit_event_id: UUID

class AuditEvent(Versioned):
    event_id: UUID
    timestamp: AwareDatetime
    trace_id: UUID
    mission_id: UUID
    module: ReasonCode
    field_ids: list[UUID]
    rule_ids: list[ReasonCode]
    representation_ids: list[ReasonCode]
    decision_code: ReasonCode
    reason_codes: list[ReasonCode]
    confidence: Probability | None
    privacy_cost: NonNegative | None
    recovery_cost: NonNegative | None
    status: ReasonCode

class SourceFileRegistration(StrictModel):
    path: str
    sha256: Fingerprint
    artifact_version: str
    declared_file_version: str | None
    version_source: Literal['FILE','M1_MANIFEST']

class CrossRuleRegistration(SourceFileRegistration):
    rule_id: ReasonCode
    categories: list[Category]

class ValidatorFileRegistration(SourceFileRegistration):
    validator_ids: Annotated[list[str], Field(min_length=1)]

class ValidatorRegistration(StrictModel):
    validator_id: str
    definition_file: str | None
    definition_sha256: Fingerprint | None
    definition_version: str | None
    implementation_version: str | None
    implementation_sha256: Fingerprint | None
    status: Literal['DECLARED_NOT_IMPLEMENTED','UNRESOLVED','IMPLEMENTED']
    referenced_by: list[str]
    reason_codes: list[ReasonCode]
    @model_validator(mode='after')
    def registration_integrity(self):
        if self.status == 'UNRESOLVED':
            if any(x is not None for x in (self.definition_file,self.definition_sha256,self.definition_version)):
                raise ValueError('UNRESOLVED_DEFINITION_MUST_BE_NULL')
        elif any(x is None for x in (self.definition_file,self.definition_sha256,self.definition_version)):
            raise ValueError('DEFINITION_REGISTRATION_INCOMPLETE')
        if self.status == 'IMPLEMENTED':
            if self.implementation_version is None or self.implementation_sha256 is None:
                raise ValueError('IMPLEMENTATION_PROVENANCE_REQUIRED')
        elif self.implementation_version is not None or self.implementation_sha256 is not None:
            raise ValueError('UNIMPLEMENTED_VALIDATOR_CANNOT_CLAIM_VERSION')
        return self

class PipelineSafeguards(StrictModel):
    missing_validator_may_pass: Literal[False]
    missing_validator_status: Literal['UNKNOWN_OR_CANDIDATE']
    cooccurrence_may_assert_same_subject: Literal[False]
    broad_lexicon_may_confirm_subcategory: Literal[False]

class PipelineManifest(StrictModel):
    schema_version: Literal['1.0.0-design.2']
    composition_version: str
    decision_ids: list[Literal['D-02','D-04']]
    source_root: str
    source_archive_sha256: Fingerprint
    source_manifest: SourceFileRegistration
    original_policy: SourceFileRegistration
    stage_order: Annotated[
        list[Literal['REGEX','DICTIONARY','CONTEXT','VALIDATION','CROSS_CATEGORY_LINKAGE','MULTI_LABEL_MERGE']],
        Field(json_schema_extra={'const': ['REGEX','DICTIONARY','CONTEXT','VALIDATION','CROSS_CATEGORY_LINKAGE','MULTI_LABEL_MERGE']}),
    ]
    cross_category_rules: Annotated[list[CrossRuleRegistration], Field(min_length=8, max_length=8)]
    validator_files: Annotated[list[ValidatorFileRegistration], Field(min_length=4, max_length=4)]
    validators: Annotated[list[ValidatorRegistration], Field(min_length=1)]
    safeguards: PipelineSafeguards
    @model_validator(mode='after')
    def exact_order_and_ids(self):
        if self.stage_order != ['REGEX','DICTIONARY','CONTEXT','VALIDATION','CROSS_CATEGORY_LINKAGE','MULTI_LABEL_MERGE']:
            raise ValueError('PIPELINE_STAGE_ORDER_INVALID')
        for values in (
            [x.rule_id for x in self.cross_category_rules],
            [x.path for x in self.cross_category_rules],
            [x.path for x in self.validator_files],
            [x.validator_id for x in self.validators],
        ):
            if len(values) != len(set(values)):
                raise ValueError('PIPELINE_REGISTRATION_DUPLICATE')
        return self

class ExperimentEpisode(Versioned):
    run_id: UUID
    episode_id: UUID
    task_id: UUID
    template_family_id: UUID
    domain: Literal['COMMERCE','CALENDAR','MESSAGING','TRAVEL']
    variant_id: str
    seed: int
    checkpoint_id: UUID | None
    synthetic_only: Literal[True]
    mock_tools_only: Literal[True]
    status: Literal['NOT_RUN','RUNNING','COMPLETED','FAILED','INCONCLUSIVE']
    final_state_correct: bool | None
    outcome_flags: list[ReasonCode]
    metrics_ref: SecureRef | None
    trace_ref: SecureRef | None
    manifest_ref: SecureRef
```

`GroupDecision` 的 field_id/source_path 是组代表字段，仅作基线共同字段；member_field_ids 才是完整覆盖范围，必须含代表字段。聚合结果的目标位置由可信 safe contract/source map 定义，不能让 optimizer 自由指定输出文本或目标路径。Phase 0 可在不改语义的前提下拆出共同 Decision 基类；若 wire 结构改变，须版本化迁移。
