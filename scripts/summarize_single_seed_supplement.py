"""Recompute field-level measurements and verify the single-seed calibration panels."""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from agent_privacy.experiments.dataset import read_dataset
from scripts.frozen_benchmark_comparison import BENCH, MODELS, OUT as ORIGINAL, panel, read_rows
from scripts.qualify_expanded_benchmark import operation, write_rows
from scripts.qualify_expanded_benchmark import TRANSIENT
from scripts.run_four_domain_ablations import METHODS as MOCK_METHODS
from scripts.run_vendor_counts import sensitivity_map


OUT = ORIGINAL.parent / 'single-seed-supplement-01'
SCHEMA = dict(sensitivity_map())
COMMON = ('B0', 'B1', 'task_reference', 'B7')
BASELINES = tuple(f'B{i}' for i in range(8))


def verify_fields(row):
    fields = [field for frame in row['frames'] for field in frame['fields']]
    assert all(f['sensitive'] == SCHEMA[frame['tool']][f['role']]
               for frame in row['frames'] for f in frame['fields'])
    kinds = Counter(f['kind'] for f in fields if f['sensitive'])
    assert (len(fields), kinds['EXACT'], kinds['OPAQUE_HANDLE']) == (
        row['total_count'], row['sensitive_plaintext'], row['sensitive_handles'])
    return kinds


def historical_rows():
    with (ORIGINAL / 'episodes.csv').open(encoding='utf-8-sig') as stream:
        decisions = {(r['model'], r['case'], r['method']): r for r in csv.DictReader(stream)
                     if r['deciding'] == 'True'}
    result = []
    for model in MODELS:
        _, _, rows = panel(model)
        retry = ORIGINAL / model / 'transport-retry.jsonl'
        for attempt, source in [(1, rows), (2, read_rows(retry) if retry.exists() else [])]:
            for row in source:
                ref = decisions[model, row['case'], row['method']]
                if int(ref['attempt']) == attempt:
                    assert ref['effective_fixture'] == row['effective_input']
                    assert int(ref['total_count']) == row['total_count'] and (ref['success'] == 'True') == row['success']
                    result.append(dict(row, model=model))
    assert len(result) == len(decisions) == 720
    return result


def fresh_panel(folder, dataset, methods):
    path = OUT / folder
    inputs = OUT / f'{dataset}.jsonl'
    cases = read_dataset(inputs)
    meta = json.loads((path / 'manifest.json').read_bytes())
    assert hashlib.sha256(inputs.read_bytes()).hexdigest() == meta['dataset_sha256']
    jobs = {(c.case_id, m, c.input_hash) for c in cases for m in methods}
    rows = read_rows(path / 'episodes.jsonl')
    assert len(rows) == len(jobs) == len(meta['jobs'])
    assert jobs == {tuple(job) for job in meta['jobs']} == {(r['case'], r['method'], r['input_hash']) for r in rows}
    for row in rows:
        assert not row.get('infrastructure_error') and row['model_ids'] in ([], [meta['model']])
        assert not row['success'] or row['model_ids'] == [meta['model']]
        assert row['calls'] == len(row['usage'])
    return [dict(row, model=meta['model']) for row in rows]


def summarize_rows(label, rows):
    kinds = Counter()
    for row in rows:
        kinds.update(verify_fields(row))
    usage = [event for row in rows for event in row.get('usage', [])]
    calls = sum(r['calls'] for r in rows)
    return dict(panel=label, method=rows[0]['method'], allocated=len(rows), completed=sum(r['success'] for r in rows),
                completed_without_lookup=sum(r['success'] and r['domain']+'.lookup' not in r['tool_sequence'] for r in rows),
                fields=sum(r['total_count'] for r in rows), sensitive=sum(kinds.values()), sensitive_exact=kinds['EXACT'],
                sensitive_handles=kinds['OPAQUE_HANDLE'], sensitive_other=sum(kinds.values()) - kinds['EXACT'] - kinds['OPAQUE_HANDLE'],
                model_calls=calls, reported_wrong=sum(r['reported_complete'] and not r['final_state_correct'] for r in rows),
                usage_known=sum(e['input_tokens'] is not None and e['output_tokens'] is not None for e in usage) if usage else None,
                input_tokens_observed=sum(e['input_tokens'] or 0 for e in usage) if usage else None,
                output_tokens_observed=sum(e['output_tokens'] or 0 for e in usage) if usage else None,
                m9_trials=sum(r['actual_m9_trials'] for r in rows) if 'actual_m9_trials' in rows[0] else None,
                recovery_requests=sum(r['recovery_requests'] for r in rows) if 'recovery_requests' in rows[0] else None)


def method_rows(label, rows, methods):
    return [summarize_rows(label, [r for r in rows if r['method'] == method]) for method in methods]


def summarize_models():
    history = historical_rows()
    frozen = {c.case_id: c for c in read_dataset(BENCH / 'benchmark.jsonl')}
    key = lambda r: (r['model'], r['case'])
    complete = {key(r) for r in history if r['method'] == 'B0' and r['success']}
    complete &= {key(r) for r in history if r['method'] == 'B7' and r['success']}
    table = method_rows('original-nine', history, COMMON)
    table += method_rows('original-both-success', [r for r in history if key(r) in complete], ['B0', 'B7'])
    ops = sorted({operation(c) for c in frozen.values()})
    influence = []
    for omitted in ops:
        rest = [r for r in history if operation(frozen[r['case']]) != omitted]
        base, broker = method_rows('leave-one-operation-out', rest, ['B0', 'B7'])
        influence.append(dict(omitted=json.dumps(omitted), pairs=base['allocated'],
                              exact_reduction=1 - broker['sensitive_exact'] / base['sensitive_exact'],
                              field_reduction=1 - broker['fields'] / base['fields'],
                              completed_difference=broker['completed'] - base['completed']))
    write_rows(OUT / 'operation-influence.csv', influence)
    panel_rows = fresh_panel('deepseek-panel', 'cases', BASELINES)
    deep = fresh_panel('deepseek-operations', 'additional-operations', COMMON)
    glm = fresh_panel('glm-operations', 'new-operations', COMMON)
    retry, = fresh_panel('glm-transport-retry', 'glm-transport-case', ['B1'])
    failed, = [r for r in glm if r['error'] in TRANSIENT]
    assert all(failed[k] == retry[k] for k in ('case', 'model', 'method', 'effective_input', 'input_hash'))
    table.append(summarize_rows('glm-new-first-attempt', [r for r in glm if r['method'] == 'B1']))
    glm[glm.index(failed)] = retry
    table += method_rows('deepseek-frozen', [r for r in panel_rows if r['case'] in frozen], BASELINES)
    calendar = [r for r in panel_rows if r['case'] not in frozen]
    table += method_rows('deepseek-calendar', calendar, BASELINES)
    fields_by_case = defaultdict(set)
    for r in panel_rows + deep + glm + history:
        fields_by_case[r['case']].add(r['effective_input'])
    assert all(len(hashes) == 1 for hashes in fields_by_case.values())
    # B5 and TaskReference use required_roles(task) and the same StudyControl.frame and recovery implementation.
    for row in calendar:
        if row['method'] in ('B0', 'B1', 'B5', 'B7'):
            deep.append(dict(row, method='task_reference' if row['method'] == 'B5' else row['method']))
    new_ids = {c.case_id for c in read_dataset(OUT / 'new-operations.jsonl')}
    for label, rows in [('deepseek-new', deep), ('glm-new', glm)]:
        assert len(rows) == len(new_ids) * 4 and {(r['case'], r['method']) for r in rows} == {
            (c, m) for c in new_ids for m in COMMON}
        table += method_rows(label, rows, COMMON)
    flips = []
    flip_pairs = []
    for folder, original in [('deepseek-negative', deep), ('glm-negative', glm)]:
        negative = fresh_panel(folder, 'negative-predicates', COMMON)
        source = {(r['case'], r['method']): r for r in original}
        for r in negative:
            prev = source[r['case'], r['method']]
            assert r['effective_input'] != prev['effective_input']
            for observation, answer in [(prev, True), (r, False)]:
                if observation['success']:
                    assert observation['answers'][-1] is answer
            flip_pairs.append(dict(model=r['model'], case=r['case'], method=r['method'],
                                   positive_pass=prev['success'], negative_pass=r['success'],
                                   both_pass=prev['success'] and r['success'],
                                   both_read=all(x['domain']+'.lookup' in x['tool_sequence'] for x in (prev, r)),
                                   positive_answer=json.dumps(prev['answers']), negative_answer=json.dumps(r['answers'])))
        table += method_rows(folder, negative, COMMON)
        flips.extend(negative)
    write_rows(OUT / 'predicate-pairs.csv', flip_pairs)
    write_rows(OUT / 'model-summary.csv', table)
    records = []
    for label, rows in [('frozen-and-calendar', panel_rows), ('new-operations', deep + glm), ('false-predicates', flips)]:
        for r in rows:
            reused = label == 'new-operations' and r['model'] == 'deepseek-v4-pro' and r['case'] == calendar[0]['case']
            records.append(dict(panel=label, reused_from_eight_method_panel=reused,
                                model=r['model'], case=r['case'], method=r['method'], completed=r['success'],
                                error=r['error'], reported=r['reported_complete'], final_correct=r['final_state_correct'],
                                writes=r['writes'], fields=r['total_count'], sensitive_exact=r['sensitive_plaintext'],
                                calls=r['calls'], m9_trials=r['actual_m9_trials'], recovery_requests=r['recovery_requests']))
    assert sum(not r['reused_from_eight_method_panel'] for r in records) == 276
    write_rows(OUT / 'model-case-results.csv', records)


def summarize_ablations():
    groups = defaultdict(list)
    oracles = []
    for folder in sorted((OUT / 'ablations').iterdir()):
        meta = json.loads((folder / 'run_manifest.json').read_bytes())
        rows = read_rows(folder / 'episodes.jsonl')
        assert meta['status'] == 'COMPLETED' and meta['seeds'] == [0]
        assert len(rows) == len(MOCK_METHODS) and {r['method'] for r in rows} == set(MOCK_METHODS)
        assert len({r['pairing_checkpoint_hash'] for r in rows}) == 1
        fixtures = set()
        for row in rows:
            assert not row['infrastructure_error']
            if row['method'] == 'ORACLE':
                oracle = row['oracle']
                fixtures.add(oracle['effective_fixture_hash'])
                oracles.append(dict(domain=folder.name, search=oracle['search_kind'], space=oracle['space_size'],
                                    evaluated=oracle['evaluated'], supported=sum(x['status']=='SUPPORTED' for x in oracle['observations']),
                                    best=oracle['best']['cost'] if oracle['best'] else None))
            else:
                fixtures.add(row['effective_fixture_hash'])
                groups[row['method']].append(row)
        assert len(fixtures) == 1
    table = []
    for method, rows in sorted(groups.items()):
        assert len(rows) == 4
        table.append(dict(method=method, completed=sum(r['task_success'] for r in rows),
                          sensitive=sum(r['sensitive_fields_exposed'] for r in rows),
                          exact=sum(r['sensitive_fields_exact'] for r in rows),
                          recovery=sum(r['recovery_requests'] for r in rows), m9=sum(r['actual_m9_trials'] for r in rows),
                          median_wall_s=round(median(r['wall_ms_including_setup'] for r in rows)/1000, 3),
                          failures='|'.join(r['domain'] + '/' + str(r['error_code']) for r in rows if not r['task_success'])))
    write_rows(OUT / 'ablation-summary.csv', table)
    write_rows(OUT / 'oracle-summary.csv', oracles)


if __name__ == '__main__':
    summarize_models()
    summarize_ablations()
