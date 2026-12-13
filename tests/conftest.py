from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

ROOT=Path(__file__).resolve().parents[1]
CASES=json.loads((ROOT/'tests/fixtures/contract_cases.json').read_text(encoding='utf-8'))


@pytest.fixture(scope='session')
def project_root():
    return ROOT


@pytest.fixture(scope='session')
def contract_cases():
    return CASES


@pytest.fixture(scope='session')
def dictionary_snapshot():
    from agent_privacy.dictionary.loader import load_dictionary
    return load_dictionary(ROOT)


@pytest.fixture
def bundle_copy(tmp_path):
    root=tmp_path/'bundle'
    for name in ('sources','configs','dictionary'):
        shutil.copytree(ROOT/name,root/name)
    return root
