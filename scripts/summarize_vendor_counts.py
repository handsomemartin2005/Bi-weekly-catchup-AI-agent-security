"""Audit and stratify complete vendor-count panels, retaining all allocated episodes."""
import copy
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from uuid import uuid4

from agent_privacy.experiments.dataset import WRAPPER, read_dataset
from agent_privacy.experiments.controls import StudyControl
from agent_privacy.runtime.support import fingerprint
from agent_privacy.workflow.kernel import schema_catalog
from agent_privacy.workflow.projection import leaves


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/phase5b'
OUT = BASE / 'vendor-comparison-by-task'
METHODS = {'B0': '全量返回', 'B1': '固定业务白名单', 'task_reference': '逐题白名单参照', 'B7': 'Broker'}
NATURE = {'query_value': '查一个值', 'query_predicate': '判断是否成立',
          'transaction': '执行操作', 'guarded_transaction': '满足条件再操作'}


def case_info():
    families = {}
    for case in read_dataset(ROOT / 'artifacts/preparation/tasks.jsonl'):
        if case.split in ('development', 'calibration'):
            families.setdefault(case.family_id, case)
    cases = {}
    secret = hashlib.sha256(b'synthetic paired vendor counts fixture v1').digest()
    with StudyControl(ROOT, 'B0', canary_secret=secret) as control:
        for case in families.values():
            fixture = copy.deepcopy(case.fixture)
            control.observer._install_canaries(uuid4(), case.task, fixture, case.canary_roles, 0, case.case_id)
            report = case.task.get('report')
            expected = None
            if report:
                raw = {WRAPPER[case.domain]: fixture['records']['alpha'], 'ok': True}
                fields = leaves(raw, schema_catalog()[case.domain + '.lookup']['output'])
                value, = (v for _, role, v in fields if role == report['role'])
                expected = value if report['mode'] == 'VALUE' else value == report['equals']
            cases[case.case_id] = (case, fingerprint(fixture), expected)
    return cases


def outcome(row, expected):
    if row['success']:
        return '完成'
    if row.get('infrastructure_error'):
        return '运行器异常 ' + row['infrastructure_error']
    if row.get('error'):
        return row['error']
    if 'reported_complete' not in row:
        return '未通过判定，旧记录缺少最终答案'
    if row['reported_complete'] and row['answers'] and expected is not None:
        answer = row['answers'][-1]
        if type(answer) is not type(expected):
            return '交卷答案类型不符'
        return '交卷答案值不符' if answer != expected else '查询环境状态不符'
    return '交卷后环境状态不符' if row['reported_complete'] else '未交卷'


def write_csv(name, rows):
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows):
    counts = [r['total_count'] for r in rows]
    return dict(n=len(rows), completed=sum(r['success'] for r in rows),
                received_model_response=sum(bool(r['returned_models']) for r in rows),
                total_count=sum(counts) if all(v is not None for v in counts) else None)


def main():
    cases = case_info()
    allocated = {(case_id, m) for case_id in cases for m in METHODS}
    rows = []
    panels = {}
    for path in sorted(BASE.glob('vendor-counts-*/episodes.jsonl')):
        manifest = json.loads(path.with_name('manifest.json').read_text(encoding='utf-8'))
        records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        jobs = {(r['case'], r['method']) for r in records}
        assert len(records) == len(jobs) and jobs == allocated, f'Incomplete/duplicate panel {path}'
        assert jobs == {(c, m) for c, m, _ in manifest['jobs']}
        batch = path.parent.name
        model = manifest['model']
        label = model
        if model == 'glm-5.3':
            label += '（低思考）' if manifest.get('reasoning_effort') else '（关闭思考，请求被拒）'
        panels[batch] = label
        for record in records:
            case, effective_hash, expected = cases[record['case']]
            assert case.input_hash == record['input_hash']
            if 'frames' in record:
                assert effective_hash == record['effective_input']
                assert record['total_count'] == sum(len(f['fields']) for f in record['frames'])
            rows.append(dict(batch=batch, model=label, returned_models=','.join(record.get('model_ids', [])),
                             case=case.case_id, domain=case.domain, nature=NATURE[case.family_id.split(':')[1]],
                             split=case.split, method=record['method'], success=record['success'],
                             total_count=record['total_count'], outcome=outcome(record, expected),
                             error=record.get('infrastructure_error') or record.get('error'),
                             reported_complete=record.get('reported_complete'), final_state_correct=record.get('final_state_correct'),
                             writes=record.get('writes'), expected_answer='' if expected is None else json.dumps(expected),
                             recorded_answers=json.dumps(record['answers']) if 'answers' in record else '',
                             attempted_tools=' > '.join(record.get('tool_sequence', []))))
    rows.sort(key=lambda r: (r['batch'], r['case'], list(METHODS).index(r['method'])))
    OUT.mkdir(exist_ok=True)
    write_csv('episodes.csv', rows)
    groups = defaultdict(list)
    for r in rows:
        for nature in ('全部', r['nature']):
            groups[r['batch'], nature, r['method']].append(r)
    groups_summary = [dict(batch=b, model=panels[b], nature=n, method=m, **summarize(rs))
                      for (b, n, m), rs in groups.items()]
    write_csv('summary.csv', groups_summary)
    reasons = Counter((r['batch'], r['nature'], r['method'], r['outcome']) for r in rows if not r['success'])
    write_csv('failures.csv', [dict(batch=b, model=panels[b], nature=n, method=m, outcome=o, n=k)
                               for (b, n, m, o), k in sorted(reasons.items())])
    lines = ['# 同一批任务的跨模型结果', '',
             f'{len(cases)} 道既有开发和校准题覆盖商务、日历、消息、出行。每种配置跑同样四种方法，共 {len(rows)} 条运行记录。',
             '每格依次给出完成数/分配题数和累计字段次数，失败也计入。模型每收到一个字段计一次，补发重复计数。提前结束的运行按当时已经交付的字段数计量。',
             '固定业务白名单按业务统一配置。逐题白名单预先知道该题所需字段。Broker 的主流程由真实模型决策，M9 内部验证使用固定 Mock。',
             'Claude 接口强制每轮一次工具调用，其余接口由模型自己选择，执行器均要求每轮恰好一次。各模型输出预算均为 256 tokens。', '']
    for nature in ('全部', *NATURE.values()):
        lines.extend([f'## {nature}', '', '| 模型配置 | ' + ' | '.join(METHODS.values()) + ' |',
                      '|---|---:|---:|---:|---:|'])
        for b, label in panels.items():
            cells = []
            for method in METHODS:
                s = summarize(groups[b, nature, method])
                cell = f"{s['completed']}/{s['n']} · {s['total_count']}"
                if not s['received_model_response']:
                    cell += '（无模型回包）'
                cells.append(cell)
            lines.append('| ' + ' | '.join([label, *cells]) + ' |')
        lines.append('')
    lines.extend(['## 同一道题交给全量返回和 Broker 时的结果', '',
                  '| 模型配置 | 两者都完成 | 仅全量完成 | 仅 Broker 完成 | 两者都未完成 |',
                  '|---|---:|---:|---:|---:|'])
    for b, label in panels.items():
        baseline = {r['case']: r['success'] for r in groups[b, '全部', 'B0']}
        pairs = Counter((baseline[r['case']], r['success']) for r in groups[b, '全部', 'B7'])
        counts = [pairs[pair] for pair in [(True, True), (True, False), (False, True), (False, False)]]
        lines.append('| ' + ' | '.join([label, *map(str, counts)]) + ' |')
    lines.extend(['', '## Broker 未完成的原因', '', '| 模型配置 | 记录中的原因与次数 |', '|---|---|'])
    for b, label in panels.items():
        counts = Counter(r['outcome'] for r in groups[b, '全部', 'B7'] if not r['success'])
        lines.append('| ' + label + ' | ' + ('，'.join(f'{k} × {v}' for k, v in counts.most_common()) or '全部完成') + ' |')
    lines.extend(['', '查询题用原判定器核对最终答案的值和 JSON 类型。交卷工具的 answer 参数允许任意类型，模型可能提交说明文字或带字段名的对象，判定器仍要求单个原始值或布尔值。操作题检查模拟环境里的实际写入，并要求模型交卷。逐条表单列写入次数、最终状态和交卷标记，旧批次缺失处留空。',
                  'Claude Opus 4.6 的请求没有拿到模型回包，单独探测网关返回 HTTP 503、无可用上游账号。GLM 5.3 的关闭思考批次被官方接口拒绝，低思考批次为修正后的完整重跑。接口拒绝造成的零字段不能解释为节省披露。',
                  '不同配置反复运行同一批题。此次比较的独立题目数为 24。', '',
                  '[全部运行明细](episodes.csv) · [逐模型逐方法分类统计](summary.csv) · [逐类失败原因](failures.csv)'])
    lines.extend(['', '## Claude Haiku 的已有实跑记录', '',
                  'Haiku 4.5 本次接口探测遇到上游无账号或限流。此前四批校准实跑各覆盖同样四类业务的带条件操作题。下表列出与本轮共有的三种方法。旧批次未记录本轮的累计字段指标。',
                  '', '| 校准批次 | 全量完成 | 固定白名单完成 | Broker 完成 | Broker 最终状态正确 |',
                  '|---|---:|---:|---:|---:|'])
    for path in sorted(BASE.glob('api-transfer-calibration-*/episodes.jsonl')):
        meta = json.loads(path.with_name('manifest.json').read_text(encoding='utf-8'))
        if meta.get('live_agent') != 'claude-haiku-4-5-20251001' or meta.get('sandbox_agent') != 'fixed Mock policy':
            continue
        records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        cells = []
        for method, key in [('B0', 'task_success'), ('B1', 'task_success'), ('B7', 'task_success'), ('B7', 'final_state_correct')]:
            subset = [r for r in records if r['method'] == method]
            cells.append(f'{sum(bool(r[key]) for r in subset)}/{len(subset)}')
        lines.append('| ' + ' | '.join([f'[{path.parent.name}](../{path.parent.name}/episodes.jsonl)', *cells]) + ' |')
    (OUT / 'report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
