"""Run the real Phase 0 engineering gate; never execute an agent or external tool."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import tomllib
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from agent_privacy.common.versions import CONTRACT_SCHEMA_VERSION
from agent_privacy import __version__
from agent_privacy.dictionary.loader import load_dictionary
from agent_privacy.schemas.export import build_contract_schema
from agent_privacy.schemas.registry import contract_models, core_models


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'artifacts/phase0/gate.json')
    args=parser.parse_args()
    target=args.output.resolve();target.parent.mkdir(parents=True,exist_ok=True)
    if target.is_relative_to((ROOT/'sources').resolve()):
        raise SystemExit('SOURCE_OUTPUT_FORBIDDEN')
    cache=ROOT/'.uv-cache';cache.mkdir(exist_ok=True)
    report={'engineering_version':__version__,'contract_version':CONTRACT_SCHEMA_VERSION,'phase':'Phase 0 static scope only','gate':'G0','status':'RUNNING','started_at_utc':datetime.now(timezone.utc).isoformat(),'python':platform.python_version(),'platform':platform.platform(),'checks':[],'runtime_modules':'OUT_OF_SCOPE_SEE_WORKFLOW_GATE','actual_m9_runs':0,'experiments_run':False}
    commands=[]

    def run(label,arguments,*,cwd=ROOT):
        env=dict(os.environ);env.pop('PYTHONPATH',None)
        start=time.monotonic()
        result=subprocess.run([str(a) for a in arguments],cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',timeout=180)
        commands.append({'check':label,'command':[str(a) for a in arguments],'exit_code':result.returncode,'elapsed_seconds':round(time.monotonic()-start,3)})
        (target.parent/(label+'.log')).write_text(result.stdout+result.stderr,encoding='utf-8')
        if result.returncode:
            raise RuntimeError(label+'_FAILED')
        report['checks'].append({'check':label,'status':'PASS'})
        return result.stdout

    uv=['uv','--cache-dir',cache]
    try:
        run('lock_check',[*uv,'--offline','lock','--check'])
        if build_contract_schema()!=json.loads((ROOT/'DATA_SCHEMA/agent_privacy.schema.json').read_text(encoding='utf-8')):
            raise RuntimeError('SCHEMA_PARITY_FAILED')
        report['schema']={'base_models':len(core_models()),'typed_and_base_models':len(contract_models()),'schema_definitions':len(build_contract_schema()['$defs']),'reviewed_schema_unchanged':True}
        report['checks'].append({'check':'native_schema_parity','status':'PASS'})
        snapshot=load_dictionary(ROOT);report['static_sources']=snapshot.report()
        if any(v.implementation_available or v.validation_status!='UNKNOWN' or v.unavailable_result().status!='UNAVAILABLE' for v in snapshot.validators.values()):
            raise RuntimeError('MISSING_VALIDATOR_FAIL_CLOSED_FAILED')
        report['checks'].append({'check':'source_lock_composition_and_validator_readiness','status':'PASS'})
        junit=target.parent/'pytest.xml'
        run('pytest',[sys.executable,'-m','pytest','tests/unit/test_contracts.py','tests/unit/test_common.py','tests/unit/test_dictionary.py','tests/unit/test_parsing.py','tests/integration/test_cli.py','tests/security/test_source_validation.py','-q','--junitxml='+str(junit)])
        suites=list(ET.parse(junit).getroot().iter('testsuite'))
        counts={k:sum(int(s.get(k,'0')) for s in suites) for k in ('tests','failures','errors','skipped')}
        if counts['tests']==0 or any(counts[k] for k in ('failures','errors','skipped')):
            raise RuntimeError('TEST_GATE_COUNTS_INVALID')
        report['tests']={**counts,'passed':counts['tests'],'junit':junit.relative_to(ROOT).as_posix() if junit.is_relative_to(ROOT) else str(junit)}
        requirements=target.parent/'requirements-runtime.lock'
        run('runtime_lock_export',[*uv,'export','--frozen','--no-dev','--no-emit-project','--format','requirements.txt','--output-file',requirements])
        wheel_dir=target.parent/'wheels';wheel_dir.mkdir(exist_ok=True)
        run('wheel_build',[*uv,'build','--wheel','--no-build-isolation','--out-dir',wheel_dir])
        wheels=sorted(wheel_dir.glob('agent_privacy-'+__version__+'-*.whl'))
        if len(wheels)!=1:
            raise RuntimeError('WHEEL_SET_INVALID')
        wheel=wheels[0]
        with tempfile.TemporaryDirectory(prefix='phase0-wheel-',dir=cache) as temp:
            private=Path(temp).resolve()
            if not private.is_relative_to(cache.resolve()):
                raise RuntimeError('TEMP_PATH_INVALID')
            environment=private/'venv'
            run('clean_wheel_environment',[*uv,'venv','--python',sys.executable,environment])
            python=environment/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
            run('locked_runtime_install',[*uv,'pip','sync','--offline','--require-hashes','--python',python,requirements])
            run('wheel_install',[*uv,'pip','install','--offline','--no-deps','--python',python,wheel])
            code="import pathlib,sys,agent_privacy; assert pathlib.Path(agent_privacy.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix)); print(agent_privacy.__version__)"
            version=run('wheel_import_outside_workspace',[python,'-c',code],cwd=private).strip()
            if version!=__version__:raise RuntimeError('INSTALLED_VERSION_INVALID')
            smoke=json.loads(run('wheel_cli_outside_workspace',[python,'-m','agent_privacy','validate-sources','--project-root',ROOT],cwd=private))
            if smoke['source_files_verified']!=323 or smoke['runtime_release_available']:
                raise RuntimeError('WHEEL_SOURCE_SMOKE_INVALID')
            run('wheel_schema_parity',[python,'-m','agent_privacy','check-schemas','--schema',ROOT/'DATA_SCHEMA/agent_privacy.schema.json'],cwd=private)
        report['wheel']={'filename':wheel.name,'sha256':hashlib.sha256(wheel.read_bytes()).hexdigest(),'clean_environment_install':'PASS','outside_workspace_import':'PASS','source_assets':'EXPLICIT_PROJECT_ROOT_REQUIRED'}
        # Check immutable sources once more after mutation tests and packaging.
        if load_dictionary(ROOT).report()!=snapshot.report():raise RuntimeError('SOURCE_POSTCHECK_FAILED')
        report['checks'].append({'check':'original_sources_postcheck','status':'PASS'})
        packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions()}
        report['environment']={'isolated_venv':sys.prefix!=sys.base_prefix,'installed_distributions':dict(sorted(packages.items()))}
        if not report['environment']['isolated_venv']:raise RuntimeError('VENV_REQUIRED')
        report['known_limitations']=[
            'Three source definitions remain unresolved; runtime validator implementations are separately registered.',
            'This source-only gate does not run M1 detection; current detector regressions are in the workflow gate.',
            'Core contract tests alone do not experimentally validate M1-M11.',
            'Current Broker and actual M9 evidence are verified by scripts/run_workflow_gate.py, not this G0 scope.',
        ]
        tracked=[ROOT/'pyproject.toml',ROOT/'uv.lock',ROOT/'configs/source_lock.json',ROOT/'configs/static_validation.json',ROOT/'dictionary/pipeline_manifest.yaml']
        tracked += sorted((ROOT/'agent_privacy').rglob('*.py'))+sorted((ROOT/'tests').rglob('*.py'))+[ROOT/'tests/fixtures/contract_cases.json',Path(__file__).resolve()]
        report['input_hashes']={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked}
        report['status']='PASS'
    except Exception as error:
        report['status']='FAIL'
        report['failure_code']=str(error) if isinstance(error,RuntimeError) else 'GATE_INTERNAL_ERROR'
    finally:
        report['commands']=commands
        report['finished_at_utc']=datetime.now(timezone.utc).isoformat()
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'gate':'G0','status':report['status'],'tests':report.get('tests'),'actual_m9_runs':0,'experiments_run':False},ensure_ascii=False))
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
