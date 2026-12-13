import json,os
from pathlib import Path
import pytest

from agent_privacy.sandbox.transport import ClosedProcess
from tests.runtime_helpers import ROOT

pytestmark=[pytest.mark.security,pytest.mark.phase4]


def test_actual_process_denies_file_stat_network_subprocess_and_native_loader(tmp_path,monkeypatch):
    marker=tmp_path/'private.txt';marker.write_text('SYNTHETIC_PRIVATE_MARKER',encoding='utf-8')
    monkeypatch.setenv('AGENT_PRIVACY_PARENT_SECRET','must-not-be-inherited')
    settings=json.loads((ROOT/'configs/runtime.json').read_text())['sandbox']
    result=ClosedProcess(settings).request({'mode':'PROBE','settings':settings,'path':str(marker)})
    assert result['checks']=={name:'BLOCKED' for name in ('read','write','stat','network','subprocess','ctypes')}
    assert 'AGENT_PRIVACY_PARENT_SECRET' not in result['environment_keys']
    assert marker.read_text()=='SYNTHETIC_PRIVATE_MARKER'
