"""Executable treatments; none can weaken the production Enforcer."""
from __future__ import annotations

from dataclasses import dataclass,replace
import copy

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.graph.knowledge import logical_hash
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import MatchedSubgraph,MatchedField
from agent_privacy.workflow.engine import WorkflowEngine


@dataclass(frozen=True)
class Variant:
    name:str
    control:str|None=None
    no_context:bool=False
    no_contract_semantics:bool=False
    no_graph:bool=False
    no_matching:bool=False
    no_propagation:bool=False
    no_canary_aux:bool=False
    no_alternatives:bool=False
    no_sandbox:bool=False
    cold_prefix:bool=False
    uniform_privacy:bool=False
    no_recovery_ranking:bool=False
    no_semantic_groups:bool=False
    inferred_contract:bool=False
    matching:str='all'
    solver:str='beam'
    structural:bool=False


VARIANTS={v.name:v for v in [
    *[Variant('B'+str(i),control=control) for i,control in enumerate(('full','allowlist','required','redaction','sensitivity','task'))],
    Variant('B6',solver='greedy'),Variant('B7'),
    Variant('A01_NO_M1_CONTEXT',no_context=True),Variant('A02_NO_M3_SEMANTICS',no_contract_semantics=True),
    Variant('A03_NO_M4_GRAPH',no_graph=True),Variant('A04_NO_M5_MATCHING',no_matching=True),
    Variant('A05_NO_M6_PROPAGATION',no_propagation=True),Variant('A06_NO_M7_AUX',no_canary_aux=True),
    Variant('A07_NO_M8_ALTERNATIVES',no_alternatives=True),Variant('A08_NO_M9_SANDBOX',no_sandbox=True),
    Variant('A09_NO_CHECKPOINT',cold_prefix=True),Variant('A10_UNIFORM_PRIVACY',uniform_privacy=True),
    Variant('A11_NO_RECOVERY_RANKING',no_recovery_ranking=True),Variant('A12_NO_SEMANTIC_GROUPS',no_semantic_groups=True),
    Variant('A13_INFERRED_CONTRACT',inferred_contract=True),Variant('A14_EXACT_MATCH',matching='exact'),
    Variant('A15_APPROXIMATE_MATCH',matching='approximate'),
]}


def strip_semantics(schema):
    if isinstance(schema,list):return [strip_semantics(v) for v in schema]
    if not isinstance(schema,dict):return schema
    return {k:strip_semantics(v) for k,v in schema.items() if not (k.startswith('x-') and k!='x-canonical-name') and k not in ('description','title')}


class ContextlessDetector:
    def __init__(self,inner):self.inner=inner
    def detect(self,*args,**kwargs):
        output=self.inner.detect(*args,**kwargs)
        records=[r.model_copy(update={'confirmation_status':'UNKNOWN','validation_status':'CANDIDATE','confirmation_basis':'KEYWORD_ONLY',
            'subcategory_confirmation_evidence':[],'confirmation_reason_codes':['STUDY_CONTEXT_REMOVED']}) for r in output.detections if r.detection_method in ('REGEX','DICTIONARY')]
        return output.model_copy(update={'detections':records,'reason_codes':['STUDY_REGEX_DICTIONARY_CANDIDATES_ONLY']})


class MatchingTreatment:
    def __init__(self,inner,variant):self.inner=inner;self.variant=variant
    def match(self,ctx,normalized,contract,graph,detections=None):
        v=self.variant
        if v.matching=='factorial_exact':
            return self.inner.match(ctx,normalized,contract,graph,detections,exact_only=True)
        if v.no_graph or v.no_matching:
            return MatchedSubgraph(**versions(graph=graph.graph_version),response_id=normalized.envelope.response_id,
                matched_fields=[MatchedField(field_id=f.field_id,graph_node_id=None,match_method='UNMATCHED',confidence=None,evidence=[],candidate_relations=[]) for f in normalized.field_registry.fields],
                nodes=[],edges=[],unmatched_field_ids=[f.field_id for f in normalized.field_registry.fields],conflict_refs=[])
        if v.matching=='approximate':
            nodes=[n for n in graph.nodes if n.node_type!='SchemaField'];ids={n.node_id for n in nodes}
            graph=graph.model_copy(update={'nodes':nodes,'edges':[e for e in graph.edges if e.source_node_id in ids and e.target_node_id in ids]})
            graph=graph.model_copy(update={'content_hash':logical_hash(graph)})
            contract=replace(contract,canonical_names={f:n.replace('_',' ') for f,n in contract.canonical_names.items()})
        result=self.inner.match(ctx,normalized,contract,graph,detections)
        if v.matching=='exact':
            kept=[m if m.match_method in ('TOOL_PATH_EXACT','CANONICAL_EXACT') else m.model_copy(update={'graph_node_id':None,'match_method':'UNMATCHED','confidence':None,'candidate_relations':[]}) for m in result.matched_fields]
            result=result.model_copy(update={'matched_fields':kept,'unmatched_field_ids':[m.field_id for m in kept if m.graph_node_id is None]})
        return result


class NecessityTreatment:
    def __init__(self,inner,variant):self.inner=inner;self.variant=variant
    def assess(self,ctx,task,*args,**kwargs):
        if self.variant.no_propagation:task=task.model_copy(update={'pending_actions':task.candidate_next_actions})
        if self.variant.no_canary_aux:kwargs['telemetry']=None
        result=self.inner.assess(ctx,task,*args,**kwargs)
        return replace(result,groups=()) if self.variant.no_semantic_groups else result


class NoSandbox:
    def __init__(self,inner):self.process=inner.process;self.trials=0;self.trials_by_role={'EXPLORATION':0,'CONFIRMATION':0}
    def evaluate(self,*args,**kwargs):raise PrivacyError(ErrorCode.EVIDENCE_UNAVAILABLE)


class StudyEngine(WorkflowEngine):
    """Protected B6/B7 and ablations. B0-B5 use the separate Mock study harness.

    Shared raw observation work is retained for several decision ablations and
    explicitly accounted for; those are not module speedup experiments.
    """
    def __init__(self,root,variant='B7',**kwargs):
        self.variant=VARIANTS[variant] if isinstance(variant,str) else variant
        if self.variant.control:raise ValueError('STUDY_CONTROL_REQUIRES_SEPARATE_HARNESS')
        super().__init__(root,**kwargs)
        self._proposal_method=self.variant.solver;self._replay_mode='COLD_PREFIX' if self.variant.cold_prefix else 'CHECKPOINT'
        self.matcher=MatchingTreatment(self.matcher,self.variant);self.necessity=NecessityTreatment(self.necessity,self.variant)
        if self.variant.no_context:self.detector=ContextlessDetector(self.detector);self.capture.detector=self.detector
        if self.variant.no_sandbox:self.evaluator=NoSandbox(self.evaluator)
        self.solver.rank_privacy=not self.variant.uniform_privacy;self.solver.rank_recovery=not self.variant.no_recovery_ranking
        self.config['study_options']=self.variant.__dict__
        if self.variant.structural:
            nodes=[node for node in self.graph.nodes if node.node_type in ('Tool','ToolVersion','SchemaField')]
            ids={node.node_id for node in nodes}
            edges=[edge for edge in self.graph.edges if edge.source_node_id in ids and edge.target_node_id in ids and edge.status=='DECLARED' and edge.relation in ('INSTANCE_OF','HAS_INPUT_FIELD','HAS_OUTPUT_FIELD')]
            self.graph=self.graph.model_copy(update={'nodes':nodes,'edges':edges})
            self.graph=self.graph.model_copy(update={'content_hash':logical_hash(self.graph)})
            self.config['graph_content_hash']=self.graph.content_hash
        if self.variant.no_graph:
            self.graph=self.graph.model_copy(update={'nodes':[],'edges':[],'source_refs':[]})
            self.graph=self.graph.model_copy(update={'content_hash':logical_hash(self.graph)})
            self.config['graph_content_hash']=self.graph.content_hash

    def _specs(self,mission):
        specs=super()._specs(mission)
        if self.variant.no_contract_semantics:
            specs={n:replace(s,input_schema=strip_semantics(s.input_schema),output_schema=strip_semantics(s.output_schema),groups=()) for n,s in specs.items()}
        if self.variant.inferred_contract:specs={n:replace(s,output_schema=None,groups=()) for n,s in specs.items()}
        return specs

    def _candidate_filter(self,task,state,captured,analysis):
        if self.variant.no_propagation and state['step_index']<len(task['steps']):
            task={**task,'steps':task['steps'][:state['step_index']+1],'completion':[],'report':None}
        return super()._candidate_filter(task,state,captured,analysis)

    def _assemble(self,mission,task,state,captured):
        prior=self._telemetry.pop(mission,None) if self.variant.no_canary_aux else None
        try:base,analysis,registry,library,costs=super()._assemble(mission,task,state,captured)
        finally:
            if prior is not None:self._telemetry[mission]=prior
        if self.variant.no_alternatives:
            candidates=[c for c in registry.core.candidates if c.kind in ('EXACT','DROP','WITHHELD')];ids={c.candidate_id for c in candidates}
            registry=replace(registry,core=registry.core.model_copy(update={'candidates':candidates}),by_id={k:v for k,v in registry.by_id.items() if k in ids},features={k:v for k,v in registry.features.items() if k in ids})
            costs=costs.model_copy(update={'costs':[c for c in costs.costs if c.candidate_id in ids]})
            base=base.model_copy(update={'candidates':registry.core,'costs':costs})
        return base,analysis,registry,library,costs

    def _protect(self,mission,*args,**kwargs):
        prior=self._telemetry.pop(mission,None) if self.variant.no_canary_aux else None
        try:return super()._protect(mission,*args,**kwargs)
        finally:
            if prior is not None:self._telemetry[mission]=prior
