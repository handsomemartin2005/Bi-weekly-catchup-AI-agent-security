from __future__ import annotations

import json
import random
from pathlib import Path

from agent_privacy.experiments.analysis import cluster_bootstrap
from agent_privacy.experiments.behavior import csv_rows
from agent_privacy.experiments.measurement import protected_measurement
from agent_privacy.experiments.runner import version_manifest
from agent_privacy.experiments.variants import StudyEngine, Variant
from agent_privacy.runtime.support import fingerprint, wire
from agent_privacy.workflow.kernel import schema_catalog


CELLS = {name:Variant(name, structural=name in 'CD', matching='factorial_exact' if name in 'BD' else 'all') for name in 'ABCD'}


class MatchObserver:
    def __init__(self, matcher):
        self.matcher = matcher
        self.rows = {}

    def match(self, ctx, normalized, contract, graph, detections=None):
        result = self.matcher.match(ctx,normalized,contract,graph,detections)
        fields = {field.field_id:field.source_path for field in normalized.field_registry.fields}
        for match in result.matched_fields:
            key=(contract.core.contract.tool.name,fields[match.field_id])
            self.rows[key]=str(match.graph_node_id) if match.graph_node_id else None
        return result


def quality(labels, observed):
    if not labels:
        return dict(reviewed=0, precision=None, recall=None, f1=None)
    true_positive=sum(actual==expected and expected is not None for actual,expected in labels)
    predicted=sum(actual is not None for actual,expected in labels)
    required=sum(expected is not None for actual,expected in labels)
    return dict(reviewed=len(labels),precision=true_positive/predicted if predicted else None,
                recall=true_positive/required if required else None,f1=2*true_positive/(predicted+required) if predicted+required else None)


def factorial(root,cases,path,*,seed=0,gold=None):
    if not cases or len({case.split for case in cases})!=1 or any(case.split=='test' for case in cases):
        raise ValueError('TEST_NOT_ADMITTED_OR_EMPTY')
    if gold and (not gold.get('reviewer') or not gold.get('adjudicator') or gold['reviewer']==gold['adjudicator'] or not gold.get('version')):
        raise ValueError('INDEPENDENT_REVIEW_REQUIRED')
    path=Path(path)
    path.mkdir(parents=True,exist_ok=False)
    manifest=dict(versions=version_manifest(root),split=cases[0].split,seed=seed,inputs={case.case_id:case.input_hash for case in cases},
                  cells={key:value.__dict__ for key,value in CELLS.items()},tool_registry_hash=fingerprint(schema_catalog()),gold_hash=fingerprint(gold),unit='template family')
    (path/'run_manifest.json').write_bytes(wire(manifest))
    rows,edges,matches,contrasts=[],[],[],[]
    metrics=('task_success','final_state_correct','sensitive_fields_exposed','weighted_privacy_cost','recovery_requests')
    order=random.Random(seed)
    for case in cases:
        paired={}
        for cell in order.sample(list(CELLS),4):
            with StudyEngine(root,CELLS[cell]) as engine:
                observer=MatchObserver(engine.matcher)
                engine.matcher=observer
                result=engine.run(case.domain,seed=seed,task=case.task,fixture=case.fixture,trace_gold=case.gold)
                outcome=result.summary|protected_measurement(engine,result)
                paired[cell]={key:outcome[key] for key in metrics}
                identity=dict(case_id=case.case_id,family_id=case.family_id,cell=cell,input_hash=case.input_hash,seed=seed,graph_hash=engine.graph.content_hash)
                rows.append(identity|paired[cell]|{'error_code':outcome['error_code']})
                triples={(str(edge.source_node_id),edge.relation,str(edge.target_node_id)) for edge in engine.graph.edges}
                expected_edges=[(tuple(item['triple']),item['present']) for item in (gold or {}).get('edges',[])]
                labels=[(triple if triple in triples else None,triple if expected else None) for triple,expected in expected_edges]
                edges.append(identity|dict(nodes=len(engine.graph.nodes),edges=len(triples),provenance_fraction=sum(bool(edge.source and edge.evidence) for edge in engine.graph.edges)/len(triples))|quality(labels,triples))
                labels=[(observer.rows.get((item['tool'],item['path'])),item['node_id']) for item in (gold or {}).get('fields',[]) if item['case_id']==case.case_id]
                matches.append(identity|dict(fields=len(observer.rows),matched=sum(value is not None for value in observer.rows.values()))|quality(labels,observer.rows))
                (path/('graph-'+cell+'.json')).write_bytes(wire(dict(hash=engine.graph.content_hash,nodes=sorted(str(node.node_id) for node in engine.graph.nodes),edges=sorted(triples))))
        for metric in metrics:
            full,exact,structure,both=(paired[cell][metric] for cell in 'ABCD')
            contrasts.append(dict(case_id=case.case_id,family_id=case.family_id,metric=metric,M4=(full-structure+exact-both)/2,M5=(full-exact+structure-both)/2,interaction=full-exact-structure+both))
    csv_rows(path/'m4_m5_factorial.csv',rows)
    csv_rows(path/'m4_graph_quality.csv',edges)
    csv_rows(path/'m5_matching_quality.csv',matches)
    csv_rows(path/'paired_contrasts.csv',contrasts)
    aggregates=[dict(metric=metric,contrast=contrast,**cluster_bootstrap([row for row in contrasts if row['metric']==metric],contrast)) for metric in metrics for contrast in ('M4','M5','interaction')]
    (path/'analysis.json').write_bytes(wire(aggregates))
    return rows
