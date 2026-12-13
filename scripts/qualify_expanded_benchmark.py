"""Publish a single domain-balanced benchmark from all nine B0 panels."""
import csv
import hashlib
import json
import sys
from collections import Counter

from agent_privacy.experiments.dataset import DOMAINS, read_dataset, write_dataset
from scripts.expand_common_benchmark import MODELS, OUT, ROOT
from scripts.qualify_common_scenarios import load_panel


NAMES = {'commerce':'电商','calendar':'日历','messaging':'消息','travel':'出行'}
KINDS = {'read':'查值','judge':'判断','action':'实际操作'}
TRANSIENT = {'PROVIDER_RATE_LIMIT','URLError','TimeoutError','TIMEOUT','HTTP_408','HTTP_429',
             'HTTP_500','HTTP_502','HTTP_503','HTTP_504'}


def prepare_retry(model):
    if model not in MODELS:
        raise ValueError('Unknown model')
    cases, _, _, rows, _ = load_panel(OUT/'new-candidates.jsonl','nine-expanded-b0-',[model],1024)
    ids = {r['case'] for r in rows if r['error'] in TRANSIENT}
    if ids:
        write_dataset([c for c in cases if c.case_id in ids], OUT/'retries'/f'{model}.jsonl')
    return ids


def kind(case):
    report = case.task.get('report')
    if not report:
        return 'action'
    return 'read' if report['mode'] == 'VALUE' else 'judge'


def operation(case):
    report = case.task.get('report') or {}
    return (case.domain, kind(case), report.get('role'), report.get('equals'))


def select(cases, common, anchors):
    groups = [[c for c in cases if c.domain == domain and c.case_id in common] for domain in DOMAINS]
    quota = min(map(len, groups))
    selected = []
    for group in groups:
        chosen = [c for c in group if c.case_id in anchors]
        remaining = [c for c in group if c.case_id not in anchors]
        while len(chosen) < quota:
            by_kind = Counter(kind(c) for c in chosen)
            by_operation = Counter(operation(c) for c in chosen)
            candidate = min(remaining, key=lambda c:(by_kind[kind(c)], by_operation[operation(c)]))
            chosen.append(candidate)
            remaining.remove(candidate)
        selected.extend(chosen)
    return selected


def write_rows(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def main():
    anchors, old_states, old_passes, old_rows, old_digest = load_panel(
        ROOT/'benchmarks/balanced-scenarios-v3/common-four.jsonl','common-four-b0-',MODELS,1024)
    new_cases, new_states, new_passes, new_rows, new_digest = load_panel(
        OUT/'new-candidates.jsonl','nine-expanded-b0-',MODELS,1024)
    assert json.loads((OUT/'models.json').read_bytes()) == MODELS
    anchor_ids = {c.case_id for c in anchors}
    assert len(anchor_ids) == 4 and all(ids == anchor_ids for ids in old_passes.values())
    cases = anchors + new_cases
    assert len({c.case_id for c in cases}) == len({c.input_hash for c in cases}) == 52
    states = {**old_states, **new_states}
    for r in old_rows + new_rows:
        r.update(attempt=1, deciding=True)
    retries = []
    original = {(r['model'],r['case']):r for r in new_rows}
    for m in MODELS:
        retry_ids = {r['case'] for r in new_rows if r['model'] == m and r['error'] in TRANSIENT}
        if not retry_ids:
            continue
        retry_cases, retry_states, retry_passes, retry_rows, _ = load_panel(
            OUT/'retries'/f'{m}.jsonl','nine-expanded-retry-b0-',[m],1024)
        assert {c.case_id for c in retry_cases} == retry_ids
        for r in retry_rows:
            first = original[m,r['case']]
            assert r['input_hash'] == first['input_hash']
            if first['effective_fixture'] and r['effective_fixture']:
                assert r['effective_fixture'] == first['effective_fixture']
            first['deciding'] = False
            r.update(attempt=2, deciding=True)
        new_passes[m].update(retry_passes[m])
        states.update(retry_states)
        retries.extend(retry_rows)
    common = anchor_ids | set.intersection(*(new_passes[m] for m in MODELS))
    selected = select(cases, common, anchor_ids)
    ids = {c.case_id for c in selected}
    assert anchor_ids <= ids <= common and len(set(Counter(c.domain for c in selected).values())) == 1
    dest = OUT/'benchmark.jsonl'
    write_dataset(selected, dest)
    assert [c.input_hash for c in read_dataset(dest)] == [c.input_hash for c in selected]
    ledger = [dict(**r, included=r['case'] in ids) for r in old_rows + new_rows + retries]
    write_rows(OUT/'episodes.csv', ledger)
    case_rows = []
    for c in cases:
        result = '入选' if c.case_id in ids else ('场景配平备用' if c.case_id in common else '未获全员通过')
        case_rows.append(dict(case=c.case_id, domain=NAMES[c.domain], kind=KINDS[kind(c)], question=c.task['user_instruction'],
                              fixture_seed=c.seed, known=json.dumps(c.task['known'],ensure_ascii=False),
                              decision=result, **{m:states[m,c.case_id] for m in MODELS}))
    write_rows(OUT/'qualification.csv',case_rows)
    totals = {m:sum(r['total_count'] for r in ledger if r['model'] == m and r['included'] and r['deciding']) for m in MODELS}
    domain_counts = Counter(c.domain for c in selected)
    manifest = dict(models=MODELS, candidates=len(cases), all_passed=len(common), selected=len(ids),
                    domains=dict(domain_counts), original_retained=len(anchor_ids), field_counts=totals,
                    source_dataset_sha256=[old_digest,new_digest], benchmark_sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),
                    transport_retries=len(retries),
                    method='B0', max_tokens=1024, call_limit=10, case_ids=[c.case_id for c in selected])
    (OUT/'qualification.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    lines = ['# 九模型共同通过的四场景 benchmark', '',
             f'定版 {len(ids)} 个合成任务实例，保留原有 4 题，新增 {len(ids)-4} 题。每道题都有 9 个指定模型在原始工具条件下分别办成的记录。', '',
             '| 场景 | 候选 | 九模型都通过 | 入选 | 查值 | 判断 | 实际操作 |', '|---|---:|---:|---:|---:|---:|---:|']
    for d in DOMAINS:
        sub = [c for c in selected if c.domain == d]
        values = [sum(c.domain == d for c in cases),sum(c.domain == d and c.case_id in common for c in cases),
                  len(sub),*(sum(kind(c) == k for c in sub) for k in KINDS)]
        lines.append('| ' + ' | '.join([NAMES[d],*map(str, values)]) + ' |')
    lines.extend(['', f'52 个候选中 {len(common)} 个获得全员通过，{len(common)-len(ids)} 个作为配平备用。以共同通过数最少的场景确定每个场景配额，原四题优先入选。其余名额优先补齐该场景较少的题型，再优先选择较少出现的字段需求或操作，同分按题池顺序。',
                  f'入选实例按业务场景、查询方式、目标字段及判断条件合并为 {len(set(map(operation,selected)))} 种需求。不同记录、操作参数或判断真值可以对应同一需求。', '',
                  '| 模型 | 候选通过数 | 入选题完成数 | 入选题总字段次数 |', '|---|---:|---:|---:|'])
    for m in MODELS:
        lines.append(f'| {m} | {len(old_passes[m])+len(new_passes[m])}/52 | {len(ids)}/{len(ids)} | {totals[m]} |')
    lines.extend(['', f'原四题复用上轮每个模型 1,024 token 的复验结果。48 道新题按同样设置各分配给九个模型一次。限流、连接和服务瞬时错误统一从相同初态补跑一次，共 {len(retries)} 次。原始任务失败直接保留。入选要求模型身份匹配、确实读过完整查询结果、交卷并通过原任务判定。操作使用本地可检查的模拟环境。总字段次数逐次累加主流程交付的工具字段，表中汇总每个入选实例的裁定运行。每次尝试的字段次数保存在明细中。', '',
                  '这些完成数描述校准题的准入记录。测量 Broker 效果时，全量返回和各方法从同一初态独立运行，完成和失败均计入。', '',
                  '[可运行题集](benchmark.jsonl) · [逐题入选原因与原题](qualification.csv) · [所有分配和字段次数](episodes.csv) · [版本与校验值](qualification.json)'])
    (OUT/'report.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--prepare-retry':
        print(len(prepare_retry(sys.argv[2])))
    else:
        main()
