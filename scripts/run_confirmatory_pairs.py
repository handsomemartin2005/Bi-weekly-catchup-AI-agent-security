"""Validate, freeze and execute the Phase 5B real-model allocation."""
import argparse
import collections
import csv
import hashlib
import json
import os
from pathlib import Path
import time

from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.dataset import make_case, read_dataset, validate_dataset
from agent_privacy.experiments.measurement import protected_measurement
from agent_privacy.experiments.model_agent import ModelAgent
from agent_privacy.experiments.runner import version_manifest
from agent_privacy.experiments.variants import StudyEngine, VARIANTS
from run_api_transfer_pairs import Gateway


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/phase5b'
PLAN = BASE / 'confirmatory-admission-01'
LABELS = BASE / 'real-calibration-01/blind-field-review.csv'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def verified_plan():
    admission = read_json(PLAN / 'admission.json')
    settings = read_json(PLAN / 'calibrated-model-settings.json')
    versions = version_manifest(ROOT)
    assets = {'allocation': PLAN / 'allocation.csv', 'model_and_m9_settings': PLAN / 'calibrated-model-settings.json',
              'live_runner': ROOT / 'scripts/run_api_transfer_pairs.py',
              'calibration_episodes': BASE / 'api-transfer-calibration-02/episodes.jsonl'}
    actual = {name:digest(path) for name, path in assets.items()}
    actual.update(implementation=versions['implementation_hash'], config=versions['configuration_hash'])
    if actual != admission['hashes']:
        raise ValueError('ALLOCATION_OR_IMPLEMENTATION_DRIFT')
    calibration = BASE / 'api-refund-calibration-03'
    for field, filename in [('calibration_manifest_sha256','manifest.json'), ('calibration_episodes_sha256','episodes.jsonl')]:
        if digest(calibration / filename) != settings[field]:
            raise ValueError('REAL_CALIBRATION_DRIFT')
    dataset = read_dataset(ROOT / 'artifacts/preparation/tasks.jsonl')
    cases = {case.case_id:case for case in dataset if case.split == 'test'}
    if validate_dataset(list(cases.values())) != admission['dataset']:
        raise ValueError('HELD_OUT_DATASET_DRIFT')
    jobs = read_csv(assets['allocation'])
    expected = {(case_id, method) for case_id in cases for method in admission['methods']}
    if len(jobs) != len(expected) or {(job['case_id'],job['method']) for job in jobs} != expected:
        raise ValueError('UNPAIRED_ALLOCATION')
    for job in jobs:
        case = cases[job['case_id']]
        if (job['family'], job['input_hash'], int(job['seed'])) != (case.family_id, case.input_hash, admission['agent_seed']):
            raise ValueError('UNPAIRED_INPUT')
    return admission, settings, cases, jobs


def review_status(labels):
    rows = read_csv(labels)
    expected = set()
    for domain in ('calendar','commerce','messaging','travel'):
        case = make_case(domain, 'guarded_transaction', 'calibration', 2087043557, slot=1)
        expected.update((case.case_id,domain+'.lookup',item.path) for item in case.gold)
    actual = {(row['case'],row['tool'],row['field']) for row in rows}
    if actual != expected or len(rows) != len(expected):
        raise ValueError('REVIEW_FIELD_COVERAGE')
    required = ('necessary', 'sensitive', 'downstream_reason', 'reviewer')
    return rows, sum(all(row[field].strip() for field in required) for row in rows)


def frozen_protocol(args, settings):
    rows, reviewed = review_status(args.labels)
    if reviewed != len(rows):
        raise ValueError(f'INDEPENDENT_REVIEW_PENDING {reviewed}/{len(rows)}')
    decision = read_json(args.decision)
    reviewers = {row['reviewer'].strip().casefold() for row in rows}
    adjudicator = decision.get('adjudicator', '').strip().casefold()
    if not adjudicator or adjudicator in reviewers or decision.get('approved') is not True or decision.get('review_sha256') != digest(args.labels):
        raise ValueError('INDEPENDENT_ADJUDICATION_REQUIRED')
    return dict(admission_sha256=digest(PLAN/'admission.json'), reviewed_labels_sha256=digest(args.labels),
                adjudication_sha256=digest(args.decision), runner_sha256=digest(Path(__file__)), settings=settings,
                reviewed_fields=reviewed, split='test', unit='workflow family', record_failures=True)


def episode(root, case, job, agent, secret, settings):
    protected = VARIANTS[job['method']].control is None
    overrides = {'sandbox':{'repetitions':settings['repetitions'], 'alpha':settings['one_sided_alpha'],
                            'success_threshold':settings['success_lower_bound']}}
    runtime_type = StudyEngine if protected else StudyControl
    with runtime_type(root, job['method'], canary_secret=secret, overrides=overrides) as runtime:
        agent.attach(runtime if protected else runtime.observer)
        options = dict(seed=int(job['seed']), pairing_key=case.case_id)
        if protected:
            result = runtime.run(case.domain, task=case.task, fixture=case.fixture, canary_roles=case.canary_roles, trace_gold=case.gold, **options)
            result.summary.update(protected_measurement(runtime, result))
        else:
            result = runtime.run(case, **options)
        metrics = ('task_success','final_state_correct','silent_wrong_state','error_code','effective_fixture_hash','sensitive_fields_exposed',
                   'sensitive_fields_exact','actual_m9_trials','tool_calls','safe_deliveries','study_deliveries','recovery_requests')
        return {key:result.summary[key] for key in metrics if key in result.summary}


def execute(args, frozen, cases, jobs):
    if read_json(args.protocol) != frozen:
        raise ValueError('FROZEN_PROTOCOL_DRIFT')
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    settings = frozen['settings']
    os.environ['AGENT_PRIVACY_LIVE_DIR'] = str(output.resolve()/'traces')
    secret = os.urandom(32)
    manifest = dict(status='RUNNING', jobs=len(jobs), protocol=frozen, canary_key_id=hashlib.sha256(secret).hexdigest())
    def save_manifest():
        temporary = output/'manifest.tmp'
        temporary.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        temporary.replace(output/'manifest.json')
    save_manifest()
    with (output/'episodes.jsonl').open('x', encoding='utf-8') as stream, (output/'requests.jsonl').open('x', encoding='utf-8') as requests:
        for ordinal, job in enumerate(jobs):
            def journal(event):
                print(json.dumps(dict(ordinal=ordinal, **event)), file=requests, flush=True)
            provider = Gateway(journal)
            agent = ModelAgent(provider, settings['confirmation_agent'], limit=settings['model_calls_per_episode'],
                               temperature=settings['temperature'], timeout=45, max_tokens=settings['max_tokens'])
            started = time.monotonic()
            record = dict(**job, ordinal=ordinal, split='test')
            try:
                record.update(episode(ROOT, cases[job['case_id']], job, agent, secret, settings))
            except Exception as exc:
                record.update(task_success=False, final_state_correct=None, infrastructure_error=type(exc).__name__)
            record.update(api_calls=agent.calls, elapsed_ms=round((time.monotonic()-started)*1000), returned_models=sorted(provider.returned_models))
            print(json.dumps(record), file=stream, flush=True)
            if provider.returned_models - {settings['confirmation_agent']}:
                raise RuntimeError('PROVIDER_MODEL_DRIFT')
    manifest['status'] = 'FINISHED'
    save_manifest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('check','freeze','execute'), default='check', nargs='?')
    parser.add_argument('--labels', type=Path, default=LABELS)
    parser.add_argument('--decision', type=Path)
    parser.add_argument('--protocol', type=Path, default=PLAN/'frozen-real-api.json')
    parser.add_argument('--output', type=Path, default=BASE/'confirmatory-api-01')
    args = parser.parse_args()
    admission, settings, cases, jobs = verified_plan()
    if args.operation == 'check':
        rows, reviewed = review_status(args.labels)
        print(json.dumps(dict(cases=len(cases), families=admission['dataset']['families'], jobs=len(jobs),
                              methods=dict(collections.Counter(job['method'] for job in jobs)), reviewed=reviewed, required=len(rows),
                              test_executed=False)))
        return
    if args.decision is None:
        parser.error('--decision must identify the independent adjudication record')
    frozen = frozen_protocol(args, settings)
    if args.operation == 'freeze':
        with args.protocol.open('x', encoding='utf-8') as stream:
            json.dump(frozen, stream, indent=2)
    else:
        execute(args, frozen, cases, jobs)


if __name__ == '__main__':
    main()
