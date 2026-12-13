"""Single-seed calibration using the four stored pilot inputs and their paired key."""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_privacy.experiments.dataset import read_dataset
from agent_privacy.experiments.runner import build_plan, execute_plan
from agent_privacy.experiments.variants import VARIANTS


ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT / 'benchmarks/results/phase5-pilot-20261118-inputs'
METHODS = ['B6', 'B7', *(m for m in VARIANTS if m.startswith('A')), 'ORACLE']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    cases = read_dataset(PILOT / 'tasks.jsonl')
    protocol = json.loads((PILOT / 'calibration_protocol.json').read_bytes())
    secret = (ROOT / 'benchmarks/results/private/phase5-pilot-20261118.key').read_bytes()
    os.environ.pop('AGENT_PRIVACY_LIVE_DIR', None)
    args.output.mkdir(parents=True, exist_ok=False)

    def run(case):
        plan = build_plan(ROOT, [case], methods=METHODS, seeds=(0,), order_seed=17, study_mode='CALIBRATION')
        bound = dict(protocol, dataset_hash=plan['dataset']['dataset_hash'],
                     implementation_hash=plan['versions']['implementation_hash'],
                     configuration_hash=plan['versions']['configuration_hash'],
                     compute_budget=plan['job_count'], oracle_limit=32)
        result = execute_plan(ROOT, [case], plan, bound, args.output / case.domain, canary_secret=secret, execute=True)
        print(case.domain, result['status'], result['records'], flush=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(run, cases))


if __name__ == '__main__':
    main()
