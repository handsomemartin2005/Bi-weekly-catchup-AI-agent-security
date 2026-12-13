"""G4 + experiment-preparation engineering gate. Never executes a formal matrix."""
from __future__ import annotations

import argparse,hashlib,json,os,subprocess,sys,tempfile,time,xml.etree.ElementTree as ET
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent_privacy import __version__
from agent_privacy.dictionary.loader import load_dictionary
from agent_privacy.experiments.contracts import StudyCase,FrozenProtocol,GoldField,CalibrationProtocol
from agent_privacy.experiments.dataset import generate_dataset,write_dataset,validate_dataset
from agent_privacy.experiments.runner import build_plan,version_manifest
from agent_privacy.schemas.export import build_contract_schema


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'artifacts/workflow/gate.json')
    parser.add_argument(
        '--allow-dependency-downloads', action='store_true',
        help='Allow the clean environment to download hash-locked dependencies.',
    )
    args = parser.parse_args(argv)
    target=args.output.resolve()
    if not target.is_relative_to((ROOT/'artifacts').resolve()):raise SystemExit('GATE_OUTPUT_MUST_BE_UNDER_ARTIFACTS')
    target.parent.mkdir(parents=True,exist_ok=True)
    report={'gate':'G4_AND_EXPERIMENT_READY','engineering_version':__version__,'status':'RUNNING','started_at_utc':datetime.now(timezone.utc).isoformat(),
        'formal_experiments_run':False,'experimentally_validated_modules':[],'checks':[],'commands':[]}
    started=time.monotonic()
    def run(label,args,*,cwd=ROOT,timeout=1800):
        env=dict(os.environ);env.pop('PYTHONPATH',None);t=time.monotonic()
        result=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',timeout=timeout)
        (target.parent/(label+'.log')).write_text(result.stdout+result.stderr,encoding='utf-8')
        report['commands'].append({'check':label,'exit_code':result.returncode,'elapsed_seconds':round(time.monotonic()-t,3)})
        if result.returncode:raise RuntimeError(label+'_FAILED')
        report['checks'].append({'check':label,'status':'PASS'});return result.stdout
    try:
        if sys.prefix==sys.base_prefix:raise RuntimeError('ISOLATED_ENVIRONMENT_REQUIRED')
        before=version_manifest(ROOT);report['versions']=before
        uv=['uv','--cache-dir',ROOT/'.uv-cache']
        run('frozen_lock',[*uv,'--offline','lock','--check'])
        sources=load_dictionary(ROOT);report['source_integrity']=sources.report()
        if report['source_integrity']['source_files_verified']!=323:raise RuntimeError('SOURCE_COVERAGE_CHANGED')
        if build_contract_schema()!=json.loads((ROOT/'DATA_SCHEMA/agent_privacy.schema.json').read_text(encoding='utf-8')):raise RuntimeError('CORE_SCHEMA_DRIFT')
        study_schemas={m.__name__:m.model_json_schema() for m in (StudyCase,FrozenProtocol,GoldField,CalibrationProtocol)}
        if study_schemas!=json.loads((ROOT/'DATA_SCHEMA/experiment.schema.json').read_text(encoding='utf-8')):raise RuntimeError('STUDY_SCHEMA_DRIFT')
        report['checks'].append({'check':'source_and_schema_parity','status':'PASS'})
        xml=target.parent/'all-tests.xml'
        run('all_tests',[sys.executable,'-m','pytest','-q','--junitxml='+str(xml)])
        suites=list(ET.parse(xml).getroot().iter('testsuite'));counts={k:sum(int(s.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}
        if not counts['tests'] or any(counts[k] for k in ('failures','errors','skipped')):raise RuntimeError('TEST_COUNTS_INVALID')
        report['tests']={**counts,'junit':xml.relative_to(ROOT).as_posix()}
        # Capture reviewable outcomes through the installed CLI, in addition to
        # assertions in independent/unit/integration/security tests.
        workflows=[]
        for domain in ('commerce','calendar','messaging','travel'):
            summary=json.loads(run('workflow_'+domain,[sys.executable,'-m','agent_privacy','workflow-smoke','--project-root',ROOT,'--domain',domain]))
            if not summary['task_success'] or summary['silent_wrong_state'] or summary['safe_deliveries']!=3:raise RuntimeError('WORKFLOW_ORACLE_FAILED')
            if summary['formal_experiments_run'] or summary['actual_m9_trials']<60:raise RuntimeError('ACTUAL_M9_EVIDENCE_MISSING')
            workflows.append(summary)
        report['workflow_smoke']=workflows
        prep=ROOT/'artifacts/preparation';prep.mkdir(parents=True,exist_ok=True)
        cases=generate_dataset();data=write_dataset(cases,prep/'tasks.jsonl');plan=build_plan(ROOT,cases)
        calibration_plan=build_plan(ROOT,cases,study_mode='CALIBRATION')
        if any(j['split']!='test' for j in plan['jobs']) or any(j['split']!='calibration' for j in calibration_plan['jobs']):raise RuntimeError('STUDY_SPLIT_CONTAMINATION')
        (prep/'execution_plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        (prep/'calibration_plan.json').write_text(json.dumps(calibration_plan,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        run('study_validate',[sys.executable,'-m','agent_privacy','study','validate','--dataset',prep/'tasks.jsonl'])
        dry=json.loads(run('study_default_dry_run',[sys.executable,'-m','agent_privacy','study','run','--project-root',ROOT,'--dataset',prep/'tasks.jsonl','--method','B7']))
        if dry['execution_started'] or dry['formal_experiments_run']:raise RuntimeError('DRY_RUN_EXECUTED')
        calibration_dry=json.loads(run('calibration_default_dry_run',[sys.executable,'-m','agent_privacy','study','run','--project-root',ROOT,'--dataset',prep/'tasks.jsonl','--method','B7','--mode','calibration']))
        if calibration_dry['execution_started'] or calibration_dry['formal_experiments_run']:raise RuntimeError('CALIBRATION_DRY_RUN_EXECUTED')
        formal=ROOT/'benchmarks/results'
        if formal.exists() and list(formal.rglob('episodes.jsonl')):raise RuntimeError('FORMAL_EXPERIMENT_RESULTS_PRESENT')
        report['preparation']={**data,'methods':plan['methods'],'planned_jobs':plan['job_count'],'planned_test_cases':plan['dataset']['cases'],'test_dataset_hash':plan['dataset']['dataset_hash'],
            'calibration_cases':calibration_plan['dataset']['cases'],'calibration_dataset_hash':calibration_plan['dataset']['dataset_hash'],'dry_run':'PASS','formal_result_files':0,
            'execution_authorization':'NOT_GIVEN_BY_THIS_GATE','calibration':'NOT_RUN','protocol_freeze':'PENDING_BEFORE_FORMAL_EXECUTION'}
        wheel_dir=target.parent/'wheels';wheel_dir.mkdir(exist_ok=True)
        req=target.parent/'requirements-runtime.lock'
        run('locked_runtime_export',[*uv,'export','--frozen','--no-dev','--no-emit-project','--format','requirements.txt','--output-file',req])
        run('wheel_build',[*uv,'build','--wheel','--no-build-isolation','--out-dir',wheel_dir])
        wheels=list(wheel_dir.glob('agent_privacy-'+__version__+'-*.whl'))
        if len(wheels)!=1:raise RuntimeError('WHEEL_SET_INVALID')
        wheel=wheels[0]
        with tempfile.TemporaryDirectory(prefix='workflow-wheel-',dir=ROOT/'.uv-cache') as tmp:
            private=Path(tmp);venv=private/'venv'
            run('clean_venv',[*uv,'venv','--python',sys.executable,venv]);python=venv/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
            install_options = [] if args.allow_dependency_downloads else ['--offline']
            run(
                'clean_locked_install',
                [*uv, 'pip', 'sync', *install_options, '--require-hashes', '--python', python, req],
            )
            run('clean_wheel_install',[*uv,'pip','install','--offline','--no-deps','--python',python,wheel])
            run('wheel_import',[python,'-I','-c',"import pathlib,sys,agent_privacy; assert pathlib.Path(agent_privacy.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix)); print(agent_privacy.__version__)"],cwd=private)
            run('wheel_schema',[python,'-I','-m','agent_privacy','check-schemas','--schema',ROOT/'DATA_SCHEMA/agent_privacy.schema.json'],cwd=private)
            run('wheel_study_dry_run',[python,'-I','-m','agent_privacy','study','run','--project-root',ROOT,'--dataset',prep/'tasks.jsonl','--method','B7'],cwd=private)
            smoke=json.loads(run('wheel_protected_workflow',[python,'-I','-m','agent_privacy','workflow-smoke','--project-root',ROOT,'--domain','commerce'],cwd=private))
            if not smoke['task_success'] or smoke['formal_experiments_run']:raise RuntimeError('CLEAN_WHEEL_WORKFLOW_FAILED')
        report['wheel']={'filename':wheel.name,'sha256':hashlib.sha256(wheel.read_bytes()).hexdigest(),'outside_workspace_protected_workflow':'PASS','locked_clean_install':'PASS'}
        if before!=version_manifest(ROOT) or load_dictionary(ROOT).report()!=sources.report():raise RuntimeError('INPUT_CHANGED_DURING_GATE')
        report['status']='PASS_ENGINEERING_EXPERIMENT_READY'
    except Exception as error:
        report['status']='FAIL';report['failure_code']=str(error) if isinstance(error,RuntimeError) else type(error).__name__
    finally:
        report['elapsed_seconds']=round(time.monotonic()-started,3);report['finished_at_utc']=datetime.now(timezone.utc).isoformat()
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:report.get(k) for k in ('gate','status','tests','failure_code','elapsed_seconds','formal_experiments_run')},ensure_ascii=False))
    return 0 if report['status']=='PASS_ENGINEERING_EXPERIMENT_READY' else 1


if __name__=='__main__':raise SystemExit(main())
