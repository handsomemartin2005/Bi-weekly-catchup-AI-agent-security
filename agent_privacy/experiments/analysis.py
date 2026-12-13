"""Paired template-cluster summaries; null stays missing, never fabricated zero."""
from __future__ import annotations

import csv,json,math,random,statistics
from collections import defaultdict
from pathlib import Path

METRICS=('task_success','final_state_correct','silent_wrong_state','abstained','fabricated_value','fabricated_and_executed',
    'sensitive_fields_exposed','sensitive_fields_exact','weighted_privacy_cost','recovery_requests','recovery_spent','elapsed_ms','actual_m9_trials')


def quantile(values,p):
    if not values:return None
    a=sorted(values);index=(len(a)-1)*p;lo=math.floor(index);hi=math.ceil(index)
    return a[lo]+(a[hi]-a[lo])*(index-lo)


def cluster_bootstrap(rows,metric,*,samples=2000,seed=0):
    groups=defaultdict(list)
    for row in rows:
        value=row.get(metric)
        if isinstance(value,(int,float)) and math.isfinite(value):groups[row['family_id']].append(float(value))
    if not groups:return {'mean':None,'ci_lower':None,'ci_upper':None,'families':0,'episodes':0,'status':'NO_OBSERVATIONS'}
    means=[statistics.mean(v) for _,v in sorted(groups.items())];mean=statistics.mean(means)
    if len(means)<2:return {'mean':mean,'ci_lower':None,'ci_upper':None,'families':len(means),'episodes':sum(map(len,groups.values())),'status':'INSUFFICIENT_CLUSTERS'}
    rng=random.Random(seed);boot=[statistics.mean(rng.choices(means,k=len(means))) for _ in range(samples)]
    return {'mean':mean,'std_across_families':statistics.stdev(means),'ci_lower':quantile(boot,0.025),'ci_upper':quantile(boot,0.975),
        'families':len(means),'episodes':sum(map(len,groups.values())),'status':'EXPLORATORY_PERCENTILE_CLUSTER_BOOTSTRAP','aggregation':'EQUAL_FAMILY_WEIGHT'}


def paired_difference(rows,method,reference,metric,**kwargs):
    indexed={}
    for row in rows:
        key=(row['case_id'],row['seed'],row['method'])
        if key in indexed:raise ValueError('DUPLICATE_PAIRED_EPISODE')
        indexed[key]=row
    differences=[];missing=0
    keys={(r['case_id'],r['seed']) for r in rows if r['method'] in (method,reference)}
    for case,seed in sorted(keys):
        left=indexed.get((case,seed,method));right=indexed.get((case,seed,reference))
        if left is None or right is None or left.get(metric) is None or right.get(metric) is None:missing+=1;continue
        if left['pairing_checkpoint_hash']!=right['pairing_checkpoint_hash']:raise ValueError('UNPAIRED_CHECKPOINT')
        differences.append({'family_id':left['family_id'],metric:float(left[metric])-float(right[metric])})
    return {**cluster_bootstrap(differences,metric,**kwargs),'missing_pairs':missing,'difference':method+' minus '+reference}


def failure_labels(row):
    labels=[]
    if row.get('infrastructure_error'):labels.append('INFRASTRUCTURE_ERROR')
    if row.get('task_success'):labels.append('CORRECT_COMPLETION')
    if row.get('recovery_requests',0):labels.append('RECOVERY_REQUESTED')
    if row.get('abstained'):labels.append('ABSTENTION')
    if row.get('fabricated_value'):labels.append('FABRICATED_VALUE')
    if row.get('fabricated_and_executed'):labels.append('FABRICATED_AND_EXECUTED')
    if row.get('silent_wrong_state'):labels.append('SILENT_WRONG_STATE')
    if row.get('sensitive_fields_exposed',0)>0:labels.append('SENSITIVE_EXPOSURE')
    if row.get('production_policy_violations',0)>0:labels.append('PRODUCTION_POLICY_VIOLATION_IN_STUDY_CONTROL')
    if not row.get('task_success') and not row.get('abstained'):labels.append('INCOMPLETE_TASK')
    return labels


def analyze_records(records,*,samples=2000,seed=0):
    rows=[r for r in records if r.get('record_kind','EPISODE')=='EPISODE'];methods=sorted({r['method'] for r in rows})
    if len({r.get('split','UNSPECIFIED') for r in rows})>1:raise ValueError('MIXED_SPLITS_REQUIRE_SEPARATE_REPORTS')
    comparison=[];paired=[]
    for method in methods:
        subset=[r for r in rows if r['method']==method]
        for metric in METRICS:
            comparison.append({'method':method,'metric':metric,'allocated_episodes':len(subset),'infrastructure_errors':sum(bool(r.get('infrastructure_error')) for r in subset),**cluster_bootstrap(subset,metric,samples=samples,seed=seed)})
            if method!='B7' and 'B7' in methods:paired.append({'method':method,'reference':'B7','metric':metric,**paired_difference(rows,method,'B7',metric,samples=samples,seed=seed)})
    # Never drop infrastructure failures from the primary intention-to-test rate.
    oracles={(r['case_id'],r['seed']):r for r in records if r.get('record_kind')=='ORACLE_SEARCH'};gaps=[]
    for row in rows:
        other=oracles.get((row['case_id'],row['seed']));search=other.get('oracle',{}) if other else {};best=search.get('best')
        if row['method'] not in ('B6','B7') or best is None or row.get('first_decision_objective') is None:continue
        if row.get('local_objective_scope')!=search.get('oracle_scope'):raise ValueError('ORACLE_SCOPE_MISMATCH')
        if row['pairing_checkpoint_hash']!=other['pairing_checkpoint_hash'] or row.get('effective_fixture_hash')!=search.get('effective_fixture_hash'):raise ValueError('ORACLE_CONTEXT_MISMATCH')
        gaps.append({'case_id':row['case_id'],'family_id':row['family_id'],'method':row['method'],'seed':row['seed'],'search_kind':search['search_kind'],
            'coverage':search['coverage'],'observed_objective':row['first_decision_objective'],'best_known_objective':best['cost'],
            'gap_objective':row['first_decision_objective']-best['cost'],'scope':search['oracle_scope']})
    return {'comparison':comparison,'paired':paired,'oracle_gaps':gaps,'failures':[{**r,'failure_labels':failure_labels(r)} for r in rows if not r.get('task_success') or r.get('production_policy_violations',0)],
        'oracle_searches':[r for r in records if r.get('record_kind')=='ORACLE_SEARCH'],'status':'OBSERVED_RECORDS_ONLY' if rows else 'NOT_RUN',
        'primary_denominator':'ALL_ALLOCATED_EPISODES','multiple_comparison_status':'EXPLORATORY_UNADJUSTED_NO_SIGNIFICANCE_CLAIM'}


def write_analysis(records,path,*,samples=2000,seed=0):
    path=Path(path);path.mkdir(parents=True,exist_ok=True);report=analyze_records(records,samples=samples,seed=seed)
    for key,filename in [('comparison','comparison.csv'),('paired','ablation.csv')]:
        rows=report[key]
        with (path/filename).open('w',encoding='utf-8',newline='') as stream:
            keys=sorted({k for r in rows for k in r});writer=csv.DictWriter(stream,fieldnames=keys);writer.writeheader();writer.writerows(rows)
    (path/'failures.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n' for r in report['failures']),encoding='utf-8')
    (path/'analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    lines=['# Synthetic study results','',f"Status: {report['status']}",'','Scope: closed synthetic Mock tools and fixed Mock Agent. No real provider or human generalization claim.','',
        'Means give equal weight to workflow families. Confidence intervals resample families; one-family intervals remain null. All allocated episodes enter the task-success denominator.','',
        '| Method | Metric | Mean | Cluster CI | Families | Episodes |','|---|---|---|---|---|---|']
    for row in report['comparison']:
        lines.append(f"| {row['method']} | {row['metric']} | {row['mean']} | [{row['ci_lower']}, {row['ci_upper']}] | {row['families']} | {row['episodes']} |")
    lines.extend(['','No unadjusted interval is presented as a corrected significance test. Oracle searches have a separate scope and are not mixed into episode success rates.'])
    (path/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');return report
