"""Freeze equal-domain cohorts using only complete, matching B0 calibration runs."""
import csv
import hashlib
import json
from argparse import ArgumentParser
from pathlib import Path

from agent_privacy.experiments.dataset import DOMAINS, read_dataset, write_dataset


ROOT = Path(__file__).resolve().parents[1]
MODELS = ('gpt', 'deepseek', 'glm', 'claude')
SLOTS = ('value', 'positive', 'negative', 'action')


def qualify(version):
    folder = ROOT / 'benchmarks' / f'balanced-scenarios-{version}'
    path = folder / 'candidates.jsonl'
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    cases = read_dataset(path)
    by_id = {case.case_id: case for case in cases}
    assert len(cases) == len(by_id) == 16
    assert {(c.domain, c.tags[0]) for c in cases} == {(d, s) for d in DOMAINS for s in SLOTS}
    expected_fixture = {}
    passed = {}
    names = {}
    available = []
    ledger = []
    for vendor in MODELS:
        panel = ROOT / 'artifacts/phase5b' / f'balanced-b0-{version}-{vendor}'
        manifest = json.loads((panel / 'manifest.json').read_bytes())
        assert manifest['dataset_sha256'] == digest
        names[vendor] = manifest['model']
        rows = [json.loads(line) for line in (panel / 'episodes.jsonl').read_bytes().splitlines()]
        assert len(rows) == len(cases) and {r['case'] for r in rows} == set(by_id)
        passed[vendor] = set()
        for r in rows:
            case = by_id[r['case']]
            assert r['method'] == 'B0' and r['input_hash'] == case.input_hash
            if 'frames' in r:
                assert expected_fixture.setdefault(case.case_id, r['effective_input']) == r['effective_input']
                assert r['total_count'] == sum(len(f['fields']) for f in r['frames'])
            received = bool(r.get('model_ids'))
            if received:
                assert r['model_ids'] == [names[vendor]]
                if vendor not in available:
                    available.append(vendor)
            looked_up = any(f['tool'] == case.domain + '.lookup' for f in r.get('frames', []))
            eligible = received and looked_up and r['success']
            if eligible:
                passed[vendor].add(case.case_id)
            ledger.append(dict(case=case.case_id, domain=case.domain, kind=case.tags[0], model=names[vendor],
                               input_hash=case.input_hash, model_replied=received, received_lookup=looked_up,
                               qualified=eligible, total_count=r['total_count'], error=r.get('infrastructure_error') or r.get('error'),
                               final_state_correct=r.get('final_state_correct'), reported_complete=r.get('reported_complete')))
    with (folder / 'qualification.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=ledger[0])
        writer.writeheader()
        writer.writerows(ledger)
    groups = {m: [m] for m in MODELS}
    groups['all-models'] = list(MODELS)
    groups['responding-models'] = available
    groups['gpt-deepseek'] = ['gpt', 'deepseek']
    lines = ['# 原始工具条件的入选结果', '', '| 模型 | 电商 | 日历 | 消息 | 出行 |', '|---|---:|---:|---:|---:|']
    for m in MODELS:
        cells = [f"{sum(c.case_id in passed[m] for c in cases if c.domain == d)}/4" if m in available else '无模型回包' for d in DOMAINS]
        lines.append('| ' + ' | '.join([names[m], *cells]) + ' |')
    lines.extend(['', '每组首先按业务场景等量取题。各场景按查值、实际操作、判断真、判断假的顺序从共同通过的题目中取相同数量。四个场景可另取题型也完全相同的子集，其中判断题成对入选。', ''])
    for label, members in groups.items():
        common = set.intersection(*(passed[m] for m in members)) if members else set()
        priority = ('value','action','positive','negative')
        by_domain = [[c for s in priority for c in cases if c.domain == d and c.tags[0] == s and c.case_id in common]
                     for d in DOMAINS]
        quota = min(map(len, by_domain))
        desc = '、'.join(names[m] for m in members)
        if quota:
            balanced = [c for domain_cases in by_domain for c in domain_cases[:quota]]
            filename = f'scenarios-{label}.jsonl'
            write_dataset(balanced, folder / filename)
            lines.append(f'- {desc} 的[场景等量题单]({filename})含 {len(balanced)} 题，每个场景 {quota} 题。')
        slots = {s for s in SLOTS if all(c.case_id in common for c in cases if c.tags[0] == s)}
        if not {'positive', 'negative'} <= slots:
            slots -= {'positive', 'negative'}
        cohort = [c for c in cases if c.tags[0] in slots]
        if cohort:
            filename = f'qualified-{label}.jsonl'
            write_dataset(cohort, folder / filename)
            lines.append(f'- {desc} 的[场景和题型同时等量题单]({filename})含 {len(cohort)} 题，每个场景 {len(cohort)//4} 题。')
        else:
            lines.append(f'- {desc} 在场景和题型同时等量时共同入选 0 题。')
    lines.extend(['', '64 条分配和每个模型的逐题准入标记见[预筛明细](qualification.csv)。无模型回包的记录表示接口未能提供能力证据。'])
    (folder / 'qualification.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('version', nargs='?', default='v3', choices=('v1', 'v2', 'v3'))
    version = parser.parse_args().version
    if version == 'v3':
        from scripts.qualify_common_scenarios import summarize
        summarize()
    else:
        qualify(version)
