"""Common measurement, independent of each method's ranking weights."""
from __future__ import annotations

from dataclasses import replace
import copy,hashlib

from agent_privacy.runtime.support import fingerprint,wire,pointer_get
from agent_privacy.workflow.kernel import schema_catalog
from agent_privacy.tool_contracts.contracts import schema_at


def exposure(tool,path,value,kind,precision,cost):
    schema=schema_catalog()[tool]['output'];part,_,_=schema_at(schema,path);part=part or {}
    labels=part.get('x-sensitive-labels',[]) or (['UNKNOWN'] if part.get('x-personal') else [])
    sensitivity=max([cost['sensitivity'].get(x.split('.')[0],1.0) for x in labels] or [cost['public_sensitivity']])
    group=next((g for g in schema_catalog()[tool]['groups'] if path in g),())
    return {'field_key':fingerprint([tool.split('.')[0],part.get('x-canonical-name',path),value]),'path':path,'role':part.get('x-canonical-name','UNKNOWN'),
        'labels':labels,'sensitive':bool(labels),'kind':kind,'precision':float(precision),'sensitivity':sensitivity,
        'weighted_cost':sensitivity*float(precision)*(1+cost['group_linkability']*max(0,len(group)-1))*cost['linkability']*cost['exposure']*cost['propagation']}


def exposure_summary(records):
    unique={}
    for item in records:
        old=unique.get(item['field_key'])
        if old is None or item['precision']>old['precision']:unique[item['field_key']]=item
    sensitive=[e for e in unique.values() if e['sensitive']]
    return {'sensitive_fields_observed':len(sensitive),'sensitive_fields_exposed':sum(e['precision']>0 for e in sensitive),
        'sensitive_fields_exact':sum(e['precision']>=1 for e in sensitive),'weighted_privacy_cost':sum(e['weighted_cost'] for e in unique.values()),
        'exposure_by_category':{category:{'observed':sum(any(x.split('.')[0]==category for x in e['labels']) for e in sensitive),
            'exposed':sum(e['precision']>0 and any(x.split('.')[0]==category for x in e['labels']) for e in sensitive)} for category in sorted({x.split('.')[0] for e in sensitive for x in e['labels']})}}


def protected_measurement(engine,result):
    mission=result.summary['mission_id'];records=[];module_records=[]
    for context in engine._contexts.values():
        captured=context['captured']
        if str(captured.normalized.envelope.mission_id)!=mission:continue
        decisions={fid:d for d in [*context['plan'].field_decisions,*context['plan'].group_decisions] for fid in (d.member_field_ids if hasattr(d,'member_field_ids') else [d.field_id])}
        for field in captured.normalized.field_registry.fields:
            decision=decisions[field.field_id];candidate=context['registry'].by_id[decision.candidate_id];precision=context['registry'].features[candidate.candidate_id]['precision']
            value=engine.store.value(engine.services.context('sandbox',captured.normalized.envelope.mission_id),field.value_ref)
            records.append(exposure(captured.normalized.envelope.tool_name,field.source_path,value,candidate.kind,precision,engine.runtime['cost']))
        module_records.append({'response_ordinal':len(module_records),'detections':len(captured.detections.detections),
            'candidate_labels':sum(r.candidate_status=='CANDIDATE' for r in captured.detections.detections),
            'confirmed_labels':sum(r.confirmation_status=='CONFIRMED' for r in captured.detections.detections),
            'unknown_labels':sum(r.confirmation_status=='UNKNOWN' for r in captured.detections.detections),
            'contract_source':captured.contract.core.contract.source,'plan_evidence_origin':context['plan'].evidence_origin,
            'candidate_count':len(context['registry'].by_id),'M2_fields':len(captured.normalized.field_registry.fields),'M2_tree_nodes':len(captured.normalized.tree.nodes),
            'M3_binding_coverage':captured.contract.core.validation.binding_coverage,'M3_validation':captured.contract.core.validation.status,
            'M4_graph_nodes':len(engine.graph.nodes),'M4_graph_edges':len(engine.graph.edges),'M4_content_hash':engine.graph.content_hash,
            'M5_match_methods':{kind:sum(m.match_method==kind for m in context['matched'].matched_fields) for kind in sorted({m.match_method for m in context['matched'].matched_fields})},
            'M6_necessity_status':{kind:sum(i.status==kind for i in context['analysis'].core.items) for kind in ('NECESSARY','CONDITIONALLY_NECESSARY','UNNECESSARY','UNKNOWN')},
            'M6_dependency_edges':len(context['analysis'].core.dependency_edges),'M8_groups':sum(len(u.field_ids)>1 for u in context['registry'].units),
            'M8_selected_kinds':{kind:sum(d.transformation_parameters.kind==kind for d in [*context['plan'].field_decisions,*context['plan'].group_decisions]) for kind in sorted({d.transformation_parameters.kind for d in [*context['plan'].field_decisions,*context['plan'].group_decisions]})},
            'M9_checkpoint_hash':context['checkpoint'].content_hash,'M10_plan_ordinal_cost':context['plan'].privacy_cost,'M11_assurance':context['plan'].assurance})
    telemetry=engine._telemetry.get(__import__('uuid').UUID(mission));canary={}
    if telemetry is not None:
        payload=engine.store.get_json(engine.services.context('canary',__import__('uuid').UUID(mission)),telemetry.events_ref)
        events=payload['events']
        canary={'canary_forbidden_direct_events':sum(e['event_type']=='DIRECT' and not e['allowed_sink'] for e in events),
            'canary_forbidden_transformed_events':sum(e['event_type']=='TRANSFORMED' and not e['allowed_sink'] for e in events),
            'canary_allowed_exposure_events':sum(e['allowed_sink'] for e in events),'canary_covered_sinks':telemetry.covered_sinks,
            'canary_behavioral_dependence':telemetry.behavioral_dependence,'canary_unsupported_transformations':telemetry.unsupported_transformations}
    selected=[e for e in engine._selected_runs if str(engine.store.metadata(engine.services.context('sandbox',__import__('uuid').UUID(mission)),e.reference).mission_id)==mission]
    local_objective={}
    if selected:
        first=engine.store.get_json(engine.services.context('sandbox',__import__('uuid').UUID(mission)),selected[0].reference,expected_kind='EVIDENCE');stats=first['recovery_statistics']
        if first.get('initial_privacy_cost') is not None:
            local_objective={'first_decision_objective':first['initial_privacy_cost']+stats['privacy_cost']+engine.runtime['cost']['recovery_lambda']*stats['interaction_cost'],
                'local_objective_scope':'FIRST_DECISION_FULL_SUFFIX_MATCHED_BOUNDED_RECOVERY'}
    return {**exposure_summary(records),**canary,**local_objective,'module_observations':module_records,'measurement_version':'gold-role-cost-v1','measurement_scope':'SYNTHETIC_FIELDS_ORDINAL_COST_NOT_HARM_PROBABILITY'}
