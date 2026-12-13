"""Versioned paired plans and opt-in execution. The default path never executes."""
from __future__ import annotations

import copy,hashlib,importlib.metadata,json,platform,random,time
from datetime import datetime,timezone
from pathlib import Path

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.experiments.analysis import write_analysis,failure_labels
from agent_privacy.experiments.contracts import FrozenProtocol,CalibrationProtocol
from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.dataset import validate_dataset
from agent_privacy.experiments.measurement import protected_measurement
from agent_privacy.experiments.oracle import oracle_case
from agent_privacy.experiments.variants import VARIANTS,StudyEngine
from agent_privacy.runtime.identity import implementation_hash
from agent_privacy.runtime.support import fingerprint,wire


def version_manifest(root):
    root=Path(root)
    paths=[*sorted((root/'configs').glob('*.json')),root/'dictionary/pipeline_manifest.yaml',root/'uv.lock',root/'pyproject.toml',root/'DATA_SCHEMA/agent_privacy.schema.json',root/'DATA_SCHEMA/experiment.schema.json']
    hashes={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    configuration={k:v for k,v in hashes.items() if k.startswith('configs/')}
    return {'implementation_hash':implementation_hash(),'configuration_hash':fingerprint(configuration),'file_hashes':hashes,
        'python':platform.python_version(),'platform':platform.platform(),'package_versions':{n:importlib.metadata.version(n) for n in ('agent-privacy','pydantic','jsonschema','PyYAML','cryptography','defusedxml','tzdata')},
        'agent_version':'mock-agent-v1','environment_version':'mock-environment-v1','oracle_version':'MOCK_STATE_ORACLE_V1','protocol_version':'study-protocol-v1'}


def build_plan(root,cases,*,methods=None,seeds=(0,1,2),order_seed=0,study_mode='CONFIRMATORY'):
    source_data=validate_dataset(cases)
    if study_mode not in ('CONFIRMATORY','CALIBRATION'):raise ValueError('UNKNOWN_STUDY_MODE')
    split='test' if study_mode=='CONFIRMATORY' else 'calibration'
    cases=[c for c in cases if c.split==split]
    data=validate_dataset(cases);methods=list(methods or [*VARIANTS,'ORACLE'])
    if len(methods)!=len(set(methods)) or any(m not in VARIANTS and m!='ORACLE' for m in methods):raise ValueError('UNKNOWN_OR_DUPLICATE_METHOD')
    if not seeds or len(seeds)!=len(set(seeds)) or any(not isinstance(s,int) or isinstance(s,bool) for s in seeds):raise ValueError('INVALID_PAIRED_SEEDS')
    jobs=[];rng=random.Random(order_seed)
    for case in sorted(cases,key=lambda c:c.case_id):
        for seed in seeds:
            paired=fingerprint({'case_input':case.input_hash,'agent_seed':seed,'agent':'mock-agent-v1','environment':'mock-environment-v1','policy':'TASK_FIELDS_V1'})
            order=list(methods);rng.shuffle(order)
            for method in order:jobs.append({'case_id':case.case_id,'family_id':case.family_id,'split':case.split,'domain':case.domain,'method':method,
                'seed':seed,'pairing_checkpoint_hash':paired,'input_hash':case.input_hash,'record_kind':'ORACLE_SEARCH' if method=='ORACLE' else 'EPISODE'})
    return {'status':'DRY_RUN_VALIDATED','formal_experiments_run':False,'execution_started':False,'study_mode':study_mode,'execution_split':split,
        'source_dataset':source_data,'dataset':data,'versions':version_manifest(root),
        'seeds':list(seeds),'order_seed':order_seed,'methods':methods,'jobs':jobs,'job_count':len(jobs),
        'checkpoint_pairing':'SAME_LOGICAL_PRE_DISCLOSURE_INPUT_AND_AGENT_RNG; PHYSICAL_CAPABILITY_IDS_ARE_MISSION_PRIVATE',
        'measurements':'SHARED_OBSERVATION_COST_REPORTED_SEPARATELY; ORDINAL_PRIVACY_WEIGHTS_UNCALIBRATED',
        'oracle_scope':'FIRST_DECISION_FULL_SUFFIX_MATCHED_BOUNDED_RECOVERY; NOT_GLOBAL_WORKFLOW_OPTIMUM',
        'strata':['domain','split','single_step/multi_step','template_family','declared/inferred','exact/approximate'],
        'formal_execution_requires':['explicit --execute',('FrozenProtocol' if study_mode=='CONFIRMATORY' else 'CalibrationProtocol')+' bound to dataset/code/config hashes','private 32-byte Canary key','new output directory']}


def engineering_case(root,case,method,*,seed=0,canary_secret=None,overrides=None):
    """One bounded engineering call. Never writes formal experiment results."""
    if method not in VARIANTS:raise ValueError('UNKNOWN_METHOD')
    started=time.perf_counter()
    if VARIANTS[method].control:
        with StudyControl(root,method,canary_secret=canary_secret,overrides=overrides) as control:return control.run(case,seed=seed,pairing_key=case.case_id)
    with StudyEngine(root,method,canary_secret=canary_secret,overrides=overrides) as engine:
        setup_ms=(time.perf_counter()-started)*1000
        result=engine.run(case.domain,seed=seed,task=case.task,fixture=case.fixture,canary_roles=case.canary_roles,pairing_key=case.case_id,trace_gold=case.gold)
        result.summary.update(protected_measurement(engine,result));result.summary['setup_ms']=setup_ms
        result.summary['scope']='ENGINEERING_STUDY_ADAPTER_VERIFICATION'
        result.summary['production_policy_violations']=0
        result.summary['checkpoint_evidence']=[{'checkpoint_id':str(e.evidence.checkpoint_id),'trials':e.evidence.trials,'successes':e.evidence.successes,
            'context_fingerprint':e.evidence.context_fingerprint,'status':e.evidence.status,'origin':e.evidence.evidence_origin} for e in engine._selected_runs]
        return result


def validate_frozen_protocol(plan,protocol):
    p=(CalibrationProtocol if plan['study_mode']=='CALIBRATION' else FrozenProtocol).model_validate(protocol)
    if p.dataset_hash!=plan['dataset']['dataset_hash'] or p.implementation_hash!=plan['versions']['implementation_hash'] or p.configuration_hash!=plan['versions']['configuration_hash']:
        raise ValueError('FROZEN_PROTOCOL_HASH_MISMATCH')
    if p.seeds!=plan['seeds'] or p.compute_budget<plan['job_count']:raise ValueError('FROZEN_PROTOCOL_BUDGET_MISMATCH')
    return p


def execute_plan(root,cases,plan,protocol,output,*,canary_secret,execute=False):
    if execute is not True:raise ValueError('EXPLICIT_EXECUTION_REQUIRED')
    frozen=validate_frozen_protocol(plan,protocol)
    if not isinstance(canary_secret,bytes) or len(canary_secret)!=32:raise ValueError('PRIVATE_32_BYTE_CANARY_KEY_REQUIRED')
    # Rebuild rather than trusting a mutated serialized plan.
    expected=build_plan(root,cases,methods=plan['methods'],seeds=plan['seeds'],order_seed=plan['order_seed'],study_mode=plan['study_mode'])
    if expected!=plan:raise ValueError('EXECUTION_PLAN_DRIFT')
    output=Path(output).resolve();root=Path(root).resolve()
    if output==root or any(output.is_relative_to(root/p) for p in ('sources','dictionary','agent_privacy','configs','DATA_SCHEMA','OLD')):raise ValueError('UNSAFE_RESULT_DIRECTORY')
    output.mkdir(parents=True,exist_ok=False)
    manifest={**plan,'status':'RUNNING','execution_started':True,'formal_experiments_run':True,'started_at_utc':datetime.now(timezone.utc).isoformat(),
        'frozen_protocol':frozen.model_dump(mode='json'),'canary_key_id':hashlib.sha256(canary_secret).hexdigest(),'private_traces_exported':False}
    (output/'run_manifest.json').write_bytes(wire(manifest));records=[];lookup={c.case_id:c for c in cases}
    # Each job, including infrastructure failure, produces a denominator record.
    with (output/'episodes.jsonl').open('wb') as stream,(output/'module_metrics.jsonl').open('wb') as modules:
        for job in plan['jobs']:
            case=lookup[job['case_id']];record=copy.deepcopy(job);started=time.perf_counter()
            try:
                if job['method']=='ORACLE':
                    with StudyEngine(root,'B7',canary_secret=canary_secret,overrides={'sandbox':{'repetitions':frozen.repetitions}}) as engine:
                        record['oracle']=oracle_case(engine,case,seed=job['seed'],limit=frozen.oracle_limit)
                else:
                    result=engineering_case(root,case,job['method'],seed=job['seed'],canary_secret=canary_secret,overrides={'sandbox':{'repetitions':frozen.repetitions}})
                    record.update(result.summary);record['scope']=plan['study_mode']+'_SYNTHETIC_STUDY';record['formal_experiments_run']=True
                    record['allocated_gold_sensitive_fields']=sum(g.sensitive for g in case.gold)
                    observations=record.pop('module_observations',[])
                    for observation in observations:modules.write(wire({**job,**observation})+b'\n')
                record['infrastructure_error']=False
            except Exception as exc:
                record.update(infrastructure_error=True,error_code=exc.code.value if isinstance(exc,PrivacyError) else 'STUDY_INFRASTRUCTURE_ERROR',
                    task_success=False,final_state_correct=False,abstained=False,silent_wrong_state=False)
            record['wall_ms_including_setup']=(time.perf_counter()-started)*1000
            record['failure_labels']=failure_labels(record) if job['record_kind']=='EPISODE' else []
            records.append(record);stream.write(wire(record)+b'\n');stream.flush()
    write_analysis(records,output,samples=frozen.bootstrap_samples,seed=plan['order_seed'])
    manifest.update(status='COMPLETED_WITH_INFRASTRUCTURE_ERRORS' if any(r['infrastructure_error'] for r in records) else 'COMPLETED',ended_at_utc=datetime.now(timezone.utc).isoformat(),
        records=len(records),infrastructure_errors=sum(r['infrastructure_error'] for r in records))
    (output/'run_manifest.json').write_bytes(wire(manifest));return manifest
