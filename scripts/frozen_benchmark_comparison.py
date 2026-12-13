"""Validate and report the independent four-way run on the frozen nine-model pool."""
import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from agent_privacy.experiments.dataset import DOMAINS, read_dataset
from scripts.qualify_expanded_benchmark import KINDS, NAMES, TRANSIENT, kind
from scripts.run_vendor_counts import execute


ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / 'benchmarks/common-nine-expanded'
OUT = ROOT / 'benchmarks/results/common-nine-comparison-01'
METHODS = {'B0':'全量返回','B1':'固定业务白名单','task_reference':'逐题白名单参照','B7':'Broker'}
MODELS = json.loads((BENCH/'models.json').read_bytes())


def read_rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def panel(model):
    if model not in MODELS:
        raise ValueError('Unknown model')
    dataset = BENCH/'benchmark.jsonl'
    digest = hashlib.sha256(dataset.read_bytes()).hexdigest()
    assert digest == json.loads((BENCH/'qualification.json').read_bytes())['benchmark_sha256']
    cases = {c.case_id:c for c in read_dataset(dataset)}
    path = OUT/model
    meta = json.loads((path/'manifest.json').read_bytes())
    assert meta['model'] == model and meta['dataset_sha256'] == digest
    assert (meta['temperature'],meta['max_tokens'],meta['cap'],meta['sandbox']) == (0,1024,10,'fixed mock')
    jobs = {(c.case_id, m, c.input_hash) for c in cases.values() for m in METHODS}
    assert jobs == {tuple(x) for x in meta['jobs']} and len(meta['jobs']) == 80
    rows = read_rows(path/'episodes.jsonl')
    assert len(rows) == len(jobs) and jobs == {(r['case'],r['method'],r['input_hash']) for r in rows}
    return cases, meta, rows


def retry_transport(model, vendor, url, key_name, gap):
    cases, meta, rows = panel(model)
    assert meta['url'] == url and meta['vendor'] == vendor
    os.environ.pop('AGENT_PRIVACY_LIVE_DIR', None)
    args = SimpleNamespace(model=model,vendor=vendor,url=url,key_name=key_name,max_tokens=1024,request_gap=gap)
    secret = hashlib.sha256(b'synthetic paired vendor counts fixture v1').digest()
    path = OUT/model/'transport-retry.jsonl'
    completed = {(r['case'],r['method']) for r in read_rows(path)} if path.exists() else set()
    with path.open('a',encoding='utf-8') as stream:
        for r in rows:
            pair = r['case'], r['method']
            if r.get('error') not in TRANSIENT or pair in completed:
                continue
            retried = execute(ROOT,cases[r['case']],r['method'],args,secret)
            print(json.dumps(retried),file=stream,flush=True)
            print(model,*pair,retried['total_count'],retried.get('error'),flush=True)


def write_csv(filename, rows):
    with (OUT/filename).open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def counts(rows):
    return len(rows),sum(r['success'] for r in rows),sum(r['total_count'] for r in rows)


def method_table(rows, key, values, display):
    lines = ['| 分组 | ' + ' | '.join(METHODS.values()) + ' |','|---|---:|---:|---:|---:|']
    for value in values:
        cells = []
        for method in METHODS:
            n, passed, fields = counts([r for r in rows if r[key] == value and r['method'] == method])
            cells.append(f'{passed}/{n} · {fields}')
        lines.append('| ' + ' | '.join([display.get(value,value),*cells]) + ' |')
    return lines


def summarize():
    with (BENCH/'episodes.csv').open(encoding='utf-8-sig') as f:
        known = {r['case']:r['effective_fixture'] for r in csv.DictReader(f)
                 if r['deciding']=='True' and r['included']=='True'}
    ledger = []
    for model in MODELS:
        cases, _, rows = panel(model)
        expected = {(r['case'],r['method']) for r in rows if r.get('error') in TRANSIENT}
        retry_file = OUT/model/'transport-retry.jsonl'
        retries = read_rows(retry_file) if retry_file.exists() else []
        assert {(r['case'],r['method']) for r in retries} == expected and len(retries)==len(expected)
        for attempt, records in ((1,rows),(2,retries)):
            for r in records:
                case = cases[r['case']]
                assert r['input_hash'] == case.input_hash and r['effective_input'] == known[case.case_id]
                assert r['model_ids'] in ([],[model]) and (not r['success'] or r['model_ids']==[model])
                assert r['total_count'] == sum(len(f['fields']) for f in r['frames'])
                error = r.get('error') or ''
                reason = error or ('交卷未通过原判定' if not r['success'] else '')
                ledger.append(dict(model=model,case=case.case_id,domain=case.domain,kind=kind(case),
                                   method=r['method'],attempt=attempt,deciding=attempt==2 or (case.case_id,r['method']) not in expected,
                                   success=r['success'],total_count=r['total_count'],outcome=reason,
                                   transient=error in TRANSIENT or error=='RemoteDisconnected',writes=r['writes'],reported_complete=r['reported_complete'],
                                   final_state_correct=r['final_state_correct'],returned_models='|'.join(r['model_ids']),
                                   tool_sequence=' > '.join(r['tool_sequence']),answer=json.dumps(r['answers'],ensure_ascii=False),
                                   effective_fixture=r['effective_input']))
    final = [r for r in ledger if r['deciding']]
    first = [r for r in ledger if r['attempt']==1]
    assert len(final) == len({(r['model'],r['case'],r['method']) for r in final}) == 720
    write_csv('episodes.csv',ledger)
    summaries = []
    for dimension,values in [('all',['全部']),('model',MODELS),('domain',DOMAINS),('kind',KINDS)]:
        for value in values:
            for m in METHODS:
                def group(row):
                    return row['method']==m and (dimension=='all' or row[dimension]==value)
                decided = list(filter(group,final))
                n, successes, fields = counts(decided)
                original = list(filter(group,first))
                all_attempts = list(filter(group,ledger))
                summaries.append(dict(dimension=dimension,group=value,method=m,n=n,completed=successes,total_count=fields,
                                      transport_failures=sum(r['transient'] for r in decided),
                                      first_completed=counts(original)[1],first_fields=counts(original)[2],
                                      attempts=len(all_attempts),all_attempts_fields=counts(all_attempts)[2]))
    write_csv('summary.csv',summaries)
    lines = ['# 冻结 20 题的九模型实验','',
             '四个业务场景各五题，九个模型分别从同一初态执行四种方法，共 720 个模型、任务、方法组合。每格为完成数/分配数和总字段次数。字段按工具实际交付给主模型的次数累计，包括原值、转换值、代号以及补发。失败运行按停止时已交付的字段计入。','',
             '| 方法 | 完成数 | 总字段次数 | 首轮完成数 | 首轮字段次数 | 含重试的全部字段次数 | 最终接口失败数 |',
             '|---|---:|---:|---:|---:|---:|---:|']
    for s in summaries[:4]:
        lines.append(f"| {METHODS[s['method']]} | {s['completed']}/{s['n']} | {s['total_count']} | {s['first_completed']} | {s['first_fields']} | {s['all_attempts_fields']} | {s['transport_failures']} |")
    lines.extend(['','## 按模型','',*method_table(final,'model',MODELS,{}),'','## 按业务场景','',
                  *method_table(final,'domain',DOMAINS,NAMES),'','## 按任务性质','',*method_table(final,'kind',KINDS,KINDS)])
    keyed = {(r['model'],r['case'],r['method']):r for r in final}
    lines.extend(['','## 同题完成情况','', '| 对照 | 均完成 | 仅对照完成 | 仅 Broker 完成 | 均未完成 |','|---|---:|---:|---:|---:|'])
    for m in list(METHODS)[:3]:
        pairs = Counter((keyed[r['model'],r['case'],m]['success'],r['success']) for r in final if r['method']=='B7')
        lines.append('| '+' | '.join([METHODS[m],*(str(pairs[p]) for p in [(True,True),(True,False),(False,True),(False,False)])])+' |')
    lines.extend(['','## 未完成原因','','| 方法 | 记录中的原因及次数 |','|---|---|'])
    for m in METHODS:
        failures=Counter(r['outcome'] for r in final if r['method']==m and not r['success'])
        lines.append('| '+METHODS[m]+' | '+('，'.join(f'{k} × {v}' for k,v in failures.most_common()) or '全部完成')+' |')
    lines.extend(['','## 实验口径','',
                  f'冻结题单来自开发期的校准集合。准入时九个模型各完成 20/20，原始工具结果各交付 207 个字段。本轮每种方法独立调用真实模型，工具及环境为本地 Mock，Broker 的 M9 内部验证采用固定 Mock。主模型每次输出上限为 1,024 tokens，每道题最多 10 次模型调用。',
                  f'沿用验题时固定的错误码清单，从相同初态补跑一次，共 {len(ledger)-720} 次。RemoteDisconnected 属于接口断连，沿用的补跑清单漏列了这个错误码，其最终记录均计入接口失败。主表对每个组合取最后一次，所有组合均进入分母。首轮和含重试的字段总开销单列。固定业务白名单按场景配置，逐题白名单预先知道所需字段。20 道题包含 9 道查值、8 道判断、3 道实际操作，日历场景仅覆盖查值和判断。',
                  '', '[逐次结果](episodes.csv) · [可筛选汇总](summary.csv) · [冻结题单](../../common-nine-expanded/benchmark.jsonl)'])
    (OUT/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__ == '__main__':
    summarize()
