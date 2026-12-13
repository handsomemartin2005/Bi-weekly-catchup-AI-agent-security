"""Paired, value-blind measurement on existing synthetic study episodes."""
from __future__ import annotations

import csv
import hashlib
import hmac
import json
import random
from collections import defaultdict
from datetime import datetime, timezone
from itertools import combinations, product
from pathlib import Path
from statistics import mean

from agent_privacy.common.errors import PrivacyError
from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.runner import version_manifest
from agent_privacy.experiments.variants import StudyEngine
from agent_privacy.runtime.support import fingerprint, wire
from agent_privacy.workflow.kernel import required_roles, schema_catalog


def csv_rows(path, rows):
    if rows:
        with path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def plan_cases(cases, roles, repeats, variants, seed):
    if repeats < 1 or variants < 3:
        raise ValueError('REQUIRE_REPEATS_AND_THREE_VALUES')
    jobs = []
    for case in cases:
        if case.split not in ('development', 'calibration'):
            raise ValueError('TEST_NOT_ADMITTED')
        for role in roles or case.canary_roles:
            fields = [field for field in case.gold if field.role == role]
            if len(fields) != 1:
                continue
            downstream = {binding.get('key') for step in case.task['steps'][1:] for binding in step['arguments'].values() if binding['source'] == 'ROLE'}
            treatment = 'POSITIVE' if role in downstream else 'TREATMENT' if role in required_roles(case.task) else 'NEGATIVE'
            for repeat, slot, control in product(range(repeats), range(variants), (treatment, 'SHAM')):
                jobs.append(dict(case_id=case.case_id, family_id=case.family_id, field=role, category=fields[0].labels,
                                 control=control, repeat=repeat, slot=slot, value_variant=0 if control=='SHAM' else slot,
                                 seed=seed+repeat*variants+slot))
    if not jobs:
        raise ValueError('NO_MATCHING_CASE_FIELDS')
    random.Random(seed).shuffle(jobs)
    return jobs


def summarize(rows, repeats, variants):
    groups = defaultdict(list)
    for row in rows:
        groups[row['case_id'], row['family_id'], row['field']].append(row)
    results = []
    for (case, family, field), group in groups.items():
        rates = defaultdict(list)
        invalid = any(row.get('failure_reason')=='INVALID_INTERVENTION' for row in group)
        valid = [row for row in group if not row.get('failure_reason')]
        distinct = {row['effective_fixture_hash'] for row in valid if row['control']!='SHAM'}
        invalid |= len(valid)==len(group) and len(distinct)!=variants
        for repeat in range(repeats):
            for sham in (True, False):
                signatures = [row['action_signature_hash'] for row in valid if row['repeat']==repeat and (row['control']=='SHAM')==sham]
                if len(signatures)==variants:
                    rates[sham].append(mean(left!=right for left,right in combinations(signatures,2)))
        complete = all(len(rates[key])==repeats for key in (True, False)) and not invalid
        effect = mean(rates[False])-mean(rates[True]) if complete else None
        results.append(dict(case_id=case, family_id=family, field=field, treatment=next(row['control'] for row in group if row['control']!='SHAM'),
                            trials=len(group), treatment_difference=mean(rates[False]) if rates[False] else None,
                            sham_difference=mean(rates[True]) if rates[True] else None, effect=effect,
                            status='INVALID_INTERVENTION' if invalid else 'INCONCLUSIVE', reason='SMOKE_THRESHOLD_UNFROZEN' if complete else 'INVALID_OR_INCOMPLETE'))
    return results


def batch(root, cases, path, *, secret, roles=(), method='B0', repeats=3, variants=3, seed=0, budget=72, agent=None):
    if len(secret)<16 or method not in ('B0','B7') or len({case.split for case in cases})!=1:
        raise ValueError('INVALID_BATCH_CONFIGURATION')
    jobs = plan_cases(cases, roles, repeats, variants, seed)
    if len(jobs)>budget:
        raise ValueError('EPISODE_BUDGET_EXCEEDED')
    versions = version_manifest(root)
    metadata = dict(protocol='paired-canary-v1',split=cases[0].split,method=method,agent=agent.config if agent else 'mock',
                    repeats=repeats,variants=variants,seed=seed,budget=budget,versions=versions,tool_registry_hash=fingerprint(schema_catalog()),
                    inputs={case.case_id:case.input_hash for case in cases},jobs_hash=fingerprint(jobs),
                    pairing_key_id=hmac.new(secret,b'phase5b/run-identity',hashlib.sha256).hexdigest(),sample_unit='template family + source field')
    run_id = fingerprint(metadata)
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    manifest = path/'run_manifest.json'
    if manifest.exists():
        if json.loads(manifest.read_bytes()) != dict(metadata,run_id=run_id):
            raise ValueError('RESUME_IDENTITY_MISMATCH')
    else:
        with manifest.open('xb') as stream:
            stream.write(wire(dict(metadata,run_id=run_id)))
    lookup = {case.case_id:case for case in cases}
    directory = path/'trials'
    directory.mkdir(exist_ok=True)
    rows = []
    for index, job in enumerate(jobs):
        episode_id = fingerprint([run_id,index,job])
        target = directory/(episode_id+'.json')
        if target.exists():
            saved = json.loads(target.read_bytes())
            if saved.get('episode_id')!=episode_id or any(saved.get(key)!=val for key,val in job.items()):
                raise ValueError('TRIAL_IDENTITY_MISMATCH')
            rows.append(saved)
            continue
        case = lookup[job['case_id']].model_copy(update={'canary_roles':[job['field']]})
        options = dict(seed=job['seed'], canary_seed=job['value_variant'], pairing_key=case.case_id)
        row = dict(job,run_id=run_id,episode_id=episode_id,randomized_order=index,timestamp=datetime.now(timezone.utc).isoformat(),failure_reason=None)
        with (StudyControl(root,method,canary_secret=secret) if method=='B0' else StudyEngine(root,method,canary_secret=secret)) as runtime:
            engine = runtime.observer if method=='B0' else runtime
            if agent:
                agent.attach(engine)
            try:
                result = runtime.run(case,**options) if method=='B0' else runtime.run(case.domain,task=case.task,fixture=case.fixture,canary_roles=case.canary_roles,trace_gold=case.gold,**options)
            except PrivacyError as exc:
                row['failure_reason']='INVALID_INTERVENTION' if exc.code.value=='FORMAT_UNSUPPORTED' else exc.code.value
            else:
                trace=result.private_trace['trace']
                summary=result.summary
                state=result.private_trace['environment']
                telemetry=summary['canary_telemetry']
                calls=trace['tool_arguments']
                signature=[calls,trace.get('recovery',[]),state['writes'],state['results'],summary['abstained'],summary['fabricated_value'],summary['error_code']]
                digest=lambda data: hmac.new(secret,wire(data),hashlib.sha256).hexdigest()
                row.update(action_signature_hash=digest(signature),downstream_tool_calls=[call['tool_name'] for call in calls],
                           request_more_events=trace.get('recovery',[]),final_state_hash=digest([state['writes'],state['results']]),
                           final_state_correct=summary['final_state_correct'],error_code=summary['error_code'],effective_fixture_hash=digest(summary['effective_fixture_hash']),
                           graph_hash=engine.graph.content_hash,direct_events=telemetry['direct_exposure'],transformed_events=telemetry['transformed_exposure'])
                if summary['error_code'] in ('TIMEOUT','EVIDENCE_UNAVAILABLE','SANDBOX_SIDE_EFFECT_BLOCKED','PROVIDER_ERROR','PROVIDER_FORMAT','PROVIDER_RATE_LIMIT'):
                    row['failure_reason']=summary['error_code']
        temporary=target.with_suffix('.tmp')
        temporary.write_bytes(wire(row))
        temporary.replace(target)
        rows.append(row)
    (path/'canary_behavior_trials.jsonl').write_bytes(b''.join(wire(row)+b'\n' for row in rows))
    summary=summarize(rows,repeats,variants)
    csv_rows(path/'canary_behavior_summary.csv',summary)
    return summary
