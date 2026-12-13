from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

pytestmark=pytest.mark.integration


def invoke(args,cwd):
    env=dict(os.environ);env.pop('PYTHONPATH',None)
    return subprocess.run([sys.executable,'-m','agent_privacy',*args],cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',timeout=30)


def test_installed_package_and_loader_from_unrelated_directory(project_root,tmp_path):
    result=invoke(['validate-sources','--project-root',str(project_root)],tmp_path)
    assert result.returncode==0 and result.stderr==''
    report=json.loads(result.stdout)
    assert report['status']=='PASS_WITH_LIMITATIONS' and report['source_files_verified']==323
    assert report['policy_cases_executed']==0 and report['experiments_run'] is False
    assert report['missing_validator_behavior']['may_pass'] is False


def test_strict_runtime_readiness_is_denied(project_root):
    result=invoke(['validate-sources','--project-root',str(project_root),'--require-implemented-validators'],project_root)
    assert result.returncode==2 and result.stdout==''
    assert json.loads(result.stderr)['error']['code']=='VALIDATOR_UNRESOLVED'


def test_schema_cli_parity_and_export(project_root,tmp_path):
    assert invoke(['check-schemas'],project_root).returncode==0
    target=tmp_path/'contracts.json'
    result=invoke(['export-schemas','--output',str(target)],project_root)
    assert result.returncode==0
    assert json.loads(target.read_text(encoding='utf-8'))==json.loads((project_root/'DATA_SCHEMA/agent_privacy.schema.json').read_text(encoding='utf-8'))


def test_export_cannot_overwrite_original_sources(project_root):
    target=project_root/'sources/agent_privacy_m1_dictionary_v1/BUILD_SUMMARY.json'
    before=target.read_bytes();result=invoke(['export-schemas','--output',str(target)],project_root)
    assert result.returncode==2 and target.read_bytes()==before
    assert json.loads(result.stderr)['error']['code']=='SOURCE_PATH_INVALID'


@pytest.mark.parametrize('args',[
    ['validate-sources','--project-root','synthetic_secret_missing_root'],
    ['synthetic_secret_invalid_command'],
    ['validate-sources','--synthetic_secret_unknown_flag'],
    ['check-schemas','--schema','synthetic_secret_missing_file'],
])
def test_cli_errors_do_not_reflect_inputs_or_tracebacks(project_root,args):
    result=invoke(args,project_root)
    assert result.returncode==2 and result.stdout==''
    value=json.loads(result.stderr)
    assert set(value['error'])=={'code','trace_id'}
    assert value['runtime_release_available'] is False
    assert 'synthetic_secret' not in result.stderr and 'Traceback' not in result.stderr


def test_unknown_legacy_command_is_denied_and_package_version_matches(project_root):
    result=invoke(['benchmark'],project_root)
    assert result.returncode==2
    result=invoke(['--version'],project_root)
    assert result.returncode==0 and result.stdout.strip()=='0.2.0'
