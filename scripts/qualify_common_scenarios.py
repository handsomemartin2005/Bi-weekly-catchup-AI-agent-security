"""Qualify a single balanced set on the intersection of the full model roster."""
import csv
import hashlib
import json
from pathlib import Path

from agent_privacy.experiments.dataset import DOMAINS, read_dataset


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'benchmarks/balanced-scenarios-v3'
NETWORK_ERRORS = {'TimeoutError','URLError','PROVIDER_RATE_LIMIT','PROVIDER_ERROR','TIMEOUT'}


def select_common(cases, models, passes):
    common = set.intersection(*(passes[m] for m in models))
    slots = [[c.case_id for c in cases if c.domain == d and c.case_id in common] for d in DOMAINS]
    quota = min(map(len, slots))
    return [case_id for group in slots for case_id in group[:quota]]


def load_panel(dataset, prefix, models, max_tokens=256):
    cases = read_dataset(dataset)
    digest = hashlib.sha256(dataset.read_bytes()).hexdigest()
    fixtures = {}
    states = {}
    passes = {m: set() for m in models}
    rows = []
    for model in models:
        folder = ROOT / 'artifacts/phase5b' / (prefix + model)
        manifest = json.loads((folder / 'manifest.json').read_bytes())
        raw = [json.loads(line) for line in (folder / 'episodes.jsonl').read_bytes().splitlines()]
        records = {r['case']: r for r in raw}
        assert manifest['dataset_sha256'] == digest and manifest['model'] == model
        assert manifest['max_tokens'] == max_tokens and manifest['cap'] == 10
        assert len(raw) == len(records) == len(cases) and set(records) == {c.case_id for c in cases}
        for case in cases:
            r = records[case.case_id]
            assert r['method'] == 'B0' and r['input_hash'] == case.input_hash
            error = r.get('error') or r.get('infrastructure_error') or ''
            ids = r.get('model_ids', [])
            frames = r.get('frames', [])
            if 'frames' in r:
                assert fixtures.setdefault(case.case_id, r['effective_input']) == r['effective_input']
                assert r['total_count'] == sum(len(f['fields']) for f in frames)
            queried = any(f['tool'] == case.domain + '.lookup' for f in frames)
            if ids == [model] and queried and r['success'] and r['final_state_correct'] and r['reported_complete']:
                states[model, case.case_id] = '通过'
                passes[model].add(case.case_id)
            elif ids != [model] or error in NETWORK_ERRORS or error.startswith('HTTP_'):
                states[model, case.case_id] = '缺证'
            else:
                states[model, case.case_id] = '未过'
            rows.append(dict(model=model, returned_models=','.join(ids), case=case.case_id, domain=case.domain,
                             task=case.task['user_instruction'], input_hash=case.input_hash,
                             effective_fixture=r.get('effective_input'), result=states[model, case.case_id],
                             total_count=r.get('total_count'), error=error, raw_panel=folder.name))
    return cases, states, passes, rows, digest


def summarize():
    models = json.loads((OUT / 'models.json').read_bytes())
    cases, states, passes, rows, digest = load_panel(OUT/'candidates.jsonl', 'common-b0-v3-', models)
    extras, extra_states, extra_passes, extra_rows, extra_digest = load_panel(
        OUT.parent/'balanced-scenarios-v3-read/candidates.jsonl', 'common-read-b0-v3-', models)
    assert not {c.case_id for c in cases}.intersection(c.case_id for c in extras)
    cases.extend(extras)
    states.update(extra_states)
    rows.extend(extra_rows)
    for m in models:
        passes[m].update(extra_passes[m])
    cases.sort(key=lambda c: (DOMAINS.index(c.domain), c.tags[0] != 'action', c.family_id))
    final_cases, final_states, final_passes, final_rows, final_digest = load_panel(
        OUT/'common-four.jsonl', 'common-four-b0-', models, max_tokens=1024)
    assert len(final_cases) == 4 and {c.domain for c in final_cases} == set(DOMAINS)
    frozen_inputs = {c.case_id: c.input_hash for c in cases}
    assert all(c.input_hash == frozen_inputs[c.case_id] for c in final_cases)
    pilot_fixtures = {r['case']:r['effective_fixture'] for r in rows if r['effective_fixture']}
    assert all(r['effective_fixture'] == pilot_fixtures[r['case']] for r in final_rows if r['effective_fixture'])
    selected = select_common(final_cases, models, final_passes)
    (OUT / 'qualification.json').write_text(json.dumps(dict(
        status='QUALIFIED' if selected else 'NO_QUALIFIED_BALANCED_SET', models=models,
        dataset_sha256=final_digest, calibration_hashes=[digest, extra_digest], selected=selected,
        candidates=len(final_cases), method='B0', output_token_limit=1024,
    ), indent=2) + '\n', encoding='utf-8')
    with (OUT / 'episodes.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=['stage','max_tokens',*rows[0]])
        writer.writeheader()
        writer.writerows(dict(stage='screen', max_tokens=256, **r) for r in rows)
        writer.writerows(dict(stage='frozen_four', max_tokens=1024, **r) for r in final_rows)
    names = dict(commerce='电商', calendar='日历', messaging='消息', travel='出行')
    kinds = {'action':'操作','value':'查值','positive':'判断','negative':'判断'}
    headers = [names[c.domain] + kinds[c.tags[0]] for c in cases]
    lines = ['# 四场景同题原始能力验题', '', '## 固定四题的独立复验', '',
             '电商查订单币种，日历查会议标题，消息判断邮件主题，出行规划并验证路线。先固定四个原始实例，再让全名单使用相同的 1,024 token 输出上限从头运行。每个场景各一题，四题均须所有模型实际通过才发布为基准。', '',
             '| 模型 | 电商 | 日历 | 消息 | 出行 |', '|---|---|---|---|---|']
    final_by_domain = {c.domain: c for c in final_cases}
    for m in models:
        lines.append('| ' + ' | '.join([m, *(final_states[m,final_by_domain[d].case_id] for d in DOMAINS)]) + ' |')
    lines.extend(['', f'最终入选 {len(selected)} 题。[固定四题原文](common-four.jsonl) · [唯一入选清单](qualification.json)', '',
                  '## 12 题的前期筛选', '',
             f'{len(models)} 个模型均分配相同的 {len(cases)} 题，每个场景各一题查值、一题判断、一题实际操作。先验判断和操作，再对全名单等量补充查值题。使用真实模型、原始工具 JSON、相同合成初态和原有成功判定。每个模型每题分配一次。', '',
             '| 模型 | ' + ' | '.join(headers) + ' |', '|---|' + '---|' * len(cases)])
    for m in models:
        lines.append('| ' + ' | '.join([m, *(states[m, c.case_id] for c in cases)]) + ' |')
    lines.extend(['', '| 候选题（相同英文原题） | 已通过模型 | 任务未通过 | 接口等原因缺证 |',
                  '|---|---:|---:|---:|'])
    for c in cases:
        counts = [sum(states[m,c.case_id] == status for m in models) for status in ('通过','未过','缺证')]
        lines.append('| ' + ' | '.join([c.task['user_instruction'], *map(str,counts)]) + ' |')
    lines.extend(['', '通过表示模型返回正确身份、读取原始工具结果并完成任务。未过表示运行到任务或工具调用判定时失败。缺证表示接口、连接或身份校验阻断了判定。',
                  '', '前期筛选的每轮输出上限为 256 tokens。Gemini 在出行查值题的诊断回包中因触及长度上限未交回工具调用，随后四题复验统一提高上限。', '',
                  'Terra、Luna 使用本机已配置的 hejuapi 接口，其余 GPT 和 Claude 使用 seamai 中转。DeepSeek、GLM 使用官方接口。Gemini 使用已配置的 seamai 中转。Opus 5.5 使用其支持的自动工具选择和默认采样参数。其他接口沿用各自可用的既有适配方式。各模型共享交卷、状态验证和每轮单次工具调用要求。',
                  '', '后续在同一份入选题单上重新运行全量和 Broker。全部正式运行计入完成数和总字段次数，补发字段按交付次数累计。',
                  '', '[判断和操作题](candidates.jsonl) · [查值题](../balanced-scenarios-v3-read/candidates.jsonl) · [固定模型名单](models.json) · [逐次结果](episodes.csv)'])
    (OUT / 'report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    summarize()
