from pathlib import Path
import csv, hashlib, json
from collections import Counter
from scripts.frozen_benchmark_comparison import BENCH, ROOT, TRANSIENT, read_dataset, read_rows

OUT = ROOT/'benchmarks/results/table19-extension-01'
CASES = {case.case_id:case for case in read_dataset(BENCH/'benchmark.jsonl')}
HASH = hashlib.sha256((BENCH/'benchmark.jsonl').read_bytes()).hexdigest()
with (BENCH/'episodes.csv').open(encoding='utf-8-sig') as f:
    FIXTURES = {r['case']:r['effective_fixture'] for r in csv.DictReader(f) if r['deciding']=='True' and r['included']=='True'}
def collect():
    models = {}
    for d in sorted(OUT.iterdir()):
        if not d.is_dir(): continue
        arms = {}
        for method in ('B0','B7'):
            p=d/method
            if not (p/'episodes.jsonl').exists():continue
            meta=json.loads((p/'manifest.json').read_bytes())
            assert (meta['dataset_sha256'],meta['model'],meta['sandbox'],meta['cap'],meta['max_tokens'])==(HASH,d.name,'fixed mock',10,1024)
            rows=read_rows(p/'episodes.jsonl')
            if len(rows)!=20:continue
            assert len({r['case'] for r in rows})==20
            retries={r['case']:r for r in read_rows(p/'retries.jsonl')} if (p/'retries.jsonl').exists() else {}
            if (p/'recovery.jsonl').exists():
                retries.update({r['case']:r for r in read_rows(p/'recovery.jsonl')})
            rows=[retries.get(r['case'],r) for r in rows]
            for r in rows:
                assert r['method']==method and r['input_hash']==CASES[r['case']].input_hash and r['effective_input']==FIXTURES[r['case']]
                fields=[v for f in r['frames'] for v in f['fields']]
                assert r['total_count']==len(fields) and r['sensitive_plaintext']==sum(f['sensitive'] and f['kind']=='EXACT' for f in fields)
            valid=sum(r['model_ids']==[d.name] and r.get('error') not in TRANSIENT|{'PROVIDER_ERROR','HTTP_400','HTTP_404','RemoteDisconnected'} for r in rows)
            arms[method]=dict(valid=valid,passed=sum(r['success'] for r in rows),fields=sum(r['total_count'] for r in rows),exact=sum(r['sensitive_plaintext'] for r in rows),errors=dict(Counter(str(r['error']) for r in rows)))
        models[d.name]=arms
    return models
if __name__=='__main__':
    (OUT/'summary.json').write_text(json.dumps(collect(),indent=2),encoding='utf8')
