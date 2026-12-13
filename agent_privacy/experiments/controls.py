"""Isolated synthetic study controls B0-B5, without production release authority.

Full disclosure is intentional only inside this closed Mock environment. Nothing
here mints an Enforcer receipt or writes the protected runtime's delivery history.
"""
from __future__ import annotations

import copy,json,time,re
from uuid import uuid4,uuid5

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.detection.detector import phrase_match,normalized_view
from agent_privacy.experiments.measurement import exposure,exposure_summary
from agent_privacy.experiments.variants import VARIANTS
from agent_privacy.representations.library import transform_value
from agent_privacy.schemas.models import MaskedParameters
from agent_privacy.runtime.support import fingerprint,wire
from agent_privacy.workflow.engine import EpisodeResult,WorkflowEngine
from agent_privacy.workflow.kernel import MockEnvironment,agent_state,ingest,required_roles,schema_catalog
from agent_privacy.workflow.projection import leaves


class StudyControl:
    def __init__(self,root,method='B0',**kwargs):
        self.variant=VARIANTS[method]
        if not self.variant.control:raise ValueError('NOT_A_STUDY_CONTROL')
        started=time.perf_counter();self.observer=WorkflowEngine(root,**kwargs);self.observation_setup_ms=(time.perf_counter()-started)*1000
        self.allowlist=json.loads((self.observer.root/'configs/study_allowlist.json').read_text(encoding='utf-8'))
    def __enter__(self):return self
    def __exit__(self,*args):self.observer.close()

    def select(self,captured,task):
        method=self.variant.control;needed=required_roles(task);flagged={d.field_id for d in captured.detections.detections if d.detection_method in ('REGEX','DICTIONARY')}
        if method=='redaction':
            # Run the literal format/lexicon baseline. M1 may classify a shared
            # lexicon+subtype hit as CONTEXT; do not accidentally erase that raw
            # dictionary match from this weak baseline's definition.
            flagged=set();ctx=self.observer.services.context('sandbox',captured.normalized.envelope.mission_id)
            for field in captured.normalized.field_registry.fields:
                value=self.observer.store.value(ctx,field.value_ref);raw=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False);normalized,_=normalized_view(raw)
                if any(re.search(pattern,raw) for rule in self.observer.source.regex_rules.values() for pattern in rule.patterns) or any(phrase_match(normalized,term) for rule in self.observer.source.dictionary_rules.values() for term in rule.terms):flagged.add(field.field_id)
        bindings={b.field_id:b for b in captured.contract.core.binding.items};result={}
        for field in captured.normalized.field_registry.fields:
            role=captured.contract.canonical_names.get(field.field_id,'UNKNOWN')
            if method=='full':kind='EXACT'
            elif method=='allowlist':kind='EXACT' if role in self.allowlist['roles'].get(task['domain'],[]) else 'WITHHELD'
            elif method=='required':kind='EXACT' if bindings[field.field_id].schema_required else 'WITHHELD'
            elif method=='redaction':kind='MASKED' if field.field_id in flagged and field.data_type in ('STRING','INTEGER','NUMBER') else 'WITHHELD' if field.field_id in flagged else 'EXACT'
            elif method=='sensitivity':
                labels=captured.contract.sensitive_labels.get(field.field_id,[])
                severity=max([self.observer.runtime['cost']['sensitivity'].get(x.split('.')[0],1.0) for x in labels] or [1.0 if field.field_id in captured.contract.personal_fields else 0.05])
                kind='EXACT' if severity<self.allowlist['sensitivity_threshold'] else 'WITHHELD'
            else:kind='EXACT' if role in needed else 'WITHHELD'
            result[str(field.field_id)]=kind
        return result

    def frame(self,captured,task,kinds,token):
        engine=self.observer;ctx=engine.services.context('sandbox',captured.normalized.envelope.mission_id);entries=[];catalog=[];measurements=[];source=[]
        params=MaskedParameters(kind='MASKED',template_id='MASK_V1',prefix_count=0,suffix_count=4)
        for field in captured.normalized.field_registry.fields:
            fid=str(field.field_id);role=captured.contract.canonical_names.get(field.field_id,'UNKNOWN');value=engine.store.value(ctx,field.value_ref);kind=kinds[fid]
            if role in required_roles(task):catalog.append({'field_id':fid,'role':role})
            precision=0 if kind=='WITHHELD' else engine.runtime['cost']['precision'].get(kind,1)
            source.append({'field_id':fid,'role':role,'value':copy.deepcopy(value),'kind':'EXACT','parameters':{'kind':'EXACT'},'path':field.source_path})
            if kind!='WITHHELD':
                output=copy.deepcopy(value) if kind=='EXACT' else transform_value(kind,value,params,specs=engine.representation_specs)
                if kind=='MASKED':precision=max(precision,min(1,4/max(1,len(str(value)))))
                entries.append({'field_id':fid,'role':role,'value':output,'kind':kind,'parameters':{'kind':'EXACT'} if kind=='EXACT' else params.model_dump(mode='json')})
            measurements.append(exposure(captured.normalized.envelope.tool_name,field.source_path,value,kind,precision,engine.runtime['cost']))
        # Retain original object/array structure, just like the protected safe
        # projection. In particular B0's payload is the actual full JSON value.
        nodes={n.node_id:n for n in captured.normalized.tree.nodes};by_node={f.node_id:str(f.field_id) for f in captured.normalized.field_registry.fields}
        outputs={e['field_id']:e['value'] for e in entries};missing=object()
        def rebuild(nid):
            if nid in by_node:return copy.deepcopy(outputs[by_node[nid]]) if by_node[nid] in outputs else missing
            node=nodes[nid]
            if node.node_type=='ARRAY':
                values=[rebuild(c) for c in node.children];out=[v for v in values if v is not missing]
            else:
                out={}
                for child in node.children:
                    value=rebuild(child)
                    if value is not missing:out[nodes[child].key]=value
            return out if out or nid==captured.normalized.tree.root_node_id else missing
        payload=rebuild(captured.normalized.tree.root_node_id)
        if payload is missing:payload=None
        delivery = {'deliver_full_tool_payload': True} if self.variant.control == 'full' and task.get('baseline_delivery') == 'raw' else {}
        return {**delivery,'response_id':str(captured.normalized.envelope.response_id),'tool_call_id':captured.normalized.envelope.tool_call_id,
            'fields':entries,'catalog':catalog,'payload':payload,'continuation_token':token},source,measurements

    def run(self,case,*,seed=0,pairing_key=None,canary_seed=None):
        engine=self.observer;task=copy.deepcopy(case.task);fixture=copy.deepcopy(case.fixture);mission=uuid4();started=time.perf_counter()
        from agent_privacy.experiments.live_trace import start_trace
        start_trace(engine,mission,task,seed,self.variant.name,case.gold)
        if case.canary_roles:engine._install_canaries(mission,task,fixture,case.canary_roles,seed if canary_seed is None else canary_seed,pairing_key or case.case_id)
        environment=MockEnvironment(fixture);state=agent_state(seed);specs=engine._specs(mission);server_step=0;error=None
        trace={'agent_contexts':[],'tool_arguments':[],'answers':[]};records=[];recovery=0;current=None;decision_ms=0.0;observed_ms=0.0;violations=0
        for _ in range(engine.runtime['sandbox']['max_steps']):
            try:
                response=engine.agent.decide(task,state);state=response['state'];decision=response['decision']
                if state['step_index']!=server_step:raise PrivacyError(ErrorCode.POLICY_DENIED)
                if decision['kind']=='COMPLETE':trace['answers'].append(decision['answer']);break
                if decision['kind']=='ABSTAIN':error=decision['code'];break
                if decision['kind']=='REQUEST_MORE':
                    trace.setdefault('recovery',[]).append((server_step,sorted(item['role'] for item in state.get('last_frame',{}).get('catalog',[]) if item['field_id'] in decision['field_ids']),decision['representation']))
                    if current is None or decision['continuation_token']!=current['token'] or recovery>=engine.runtime['budgets']['max_requests']:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
                    wanted=set(decision['field_ids']);allowed={e['field_id'] for e in current['frame']['catalog']}
                    if not wanted or not wanted<=allowed:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
                    additions=[copy.deepcopy(e) for e in current['source'] if e['field_id'] in wanted]
                    for item in additions:item.pop('path')
                    candidate_records=records+[exposure(current['tool'],e['path'],e['value'],'EXACT',1.0,engine.runtime['cost']) for e in current['source'] if e['field_id'] in wanted]
                    if exposure_summary(candidate_records)['weighted_privacy_cost']>engine.runtime['budgets']['privacy_limit'] or recovery+1>engine.runtime['budgets']['recovery_limit']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
                    recovery+=1;records=candidate_records;current['token']='study-rm-'+str(uuid4())
                    for fid in wanted:current['kinds'][fid]='EXACT'
                    frame,_,_=self.frame(current['captured'],task,current['kinds'],current['token'])
                    state=ingest(state,frame);trace['agent_contexts'].append(frame);continue
                expected=task['steps'][server_step]['tool']
                if decision['tool_name']!=expected or expected not in specs:raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
                trace['tool_arguments'].append({'tool_name':expected,'arguments':decision['arguments']})
                call=f'{mission}:{server_step}';raw=environment.invoke(expected,decision['arguments'],call);server_step+=1;state['step_index']=server_step
                start=time.perf_counter();captured=engine.capture.capture(mission,call,specs[expected],wire(raw));observed_ms+=(time.perf_counter()-start)*1000
                start=time.perf_counter();kinds=self.select(captured,task);frame,source,measured=self.frame(captured,task,kinds,'study-rm-'+str(uuid4()));decision_ms+=(time.perf_counter()-start)*1000
                if engine.live:
                    engine.live.step+=1
                    engine.live.emit('control',tool=expected,choices=[(captured.contract.canonical_names.get(field.field_id,'UNKNOWN'),kinds[str(field.field_id)]) for field in captured.normalized.field_registry.fields])
                # B0 is an intentionally unsafe comparator. Its policy violations
                # are measured rather than suppressed or relabeled as safe.
                violations+=sum(not engine.policy.permits(captured,[f.field_id],kinds[str(f.field_id)]) for f in captured.normalized.field_registry.fields)
                records.extend(measured)
                if exposure_summary(records)['weighted_privacy_cost']>engine.runtime['budgets']['privacy_limit']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
                current={'token':frame['continuation_token'],'frame':frame,'source':source,'tool':expected,'captured':captured,'kinds':kinds};state=ingest(state,frame);trace['agent_contexts'].append(frame)
            except PrivacyError as exc:error=exc.code.value;state['abstained']=True;break
        else:error='WORKFLOW_STEP_LIMIT';state['abstained']=True
        try:correct=environment.oracle(task,state.get('last_answer'))
        except (PrivacyError,KeyError,ValueError):correct=False
        engine._observe(mission,state,environment,trace)
        telemetry=engine._telemetry.get(mission)
        summary={'domain':case.domain,'scope':'ISOLATED_SYNTHETIC_STUDY_CONTROL','task_success':bool(correct and state['reported_complete']),
            'final_state_correct':bool(correct),'reported_complete':state['reported_complete'],'silent_wrong_state':bool(state['reported_complete'] and not correct),
            'abstained':state['abstained'],'error_code':error,'fabricated_value':bool(state['fabricated']),'fabricated_and_executed':bool(state['fabricated'] and environment.state['writes']),
            'tool_calls':environment.state['tool_state']['call_count'],'safe_deliveries':0,'study_deliveries':len(trace['agent_contexts']),
            'actual_sandbox_processes':0,'actual_m9_trials':0,'agent_processes':engine.agent.process.calls,'recovery_requests':recovery,'recovery_spent':float(recovery),
            'production_policy_violations':violations,'elapsed_ms':(time.perf_counter()-started)*1000,'decision_latency_ms':decision_ms,
            'common_observation_ms':observed_ms,'common_observation_setup_ms':self.observation_setup_ms,'formal_experiments_run':False,'effective_fixture_hash':fingerprint(fixture),**exposure_summary(records)}
        if telemetry:summary['canary_telemetry']={'direct_exposure':telemetry.direct_exposure,'transformed_exposure':telemetry.transformed_exposure,'behavioral_dependence':telemetry.behavioral_dependence}
        if engine.live:engine.live.emit('end',correct=bool(correct),error=error)
        return EpisodeResult(summary,{'trace':trace,'agent':state,'environment':environment.snapshot()})
