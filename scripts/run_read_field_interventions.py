"""Replay the first post-lookup decision for the three non-transport B7-only wins."""
import argparse
import copy
import hashlib
import json
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.model_agent import ModelAgent, ProviderFailure
from agent_privacy.runtime.support import fingerprint, wire
from agent_privacy.workflow.kernel import schema_catalog
from agent_privacy.workflow.projection import leaves
from scripts.frozen_benchmark_comparison import ROOT, panel
from scripts.run_vendor_counts import CompatibleGateway
from agent_privacy.experiments.variants import StudyEngine


CASES = {
    'messaging': ('gpt-6.1-terra', 'common-nine:messaging:read:reply_to:71401'),
    'travel': ('gpt-6.1-terra', 'common-nine:travel:read:formatted_address:71500'),
    'commerce': ('gpt-6-sol', 'balanced-v3-read:commerce:query_value:61000'),
}
SECRET = hashlib.sha256(b'synthetic paired vendor counts fixture v1').digest()


class PrefixRecorder:
    """Canonical correct lookup, followed by capture of the actual public API input."""
    name = 'fixed-lookup-recorder'
    def __init__(self, domain):
        self.domain = domain

    def generate(self, messages, tools, config):
        if messages[-1]['role'] == 'tool':
            self.messages = copy.deepcopy(messages)
            self.tools = copy.deepcopy(tools)
            action = dict(name='abstain', arguments={})
        else:
            action = dict(name=self.domain+'__lookup', arguments={'lookup_key':'alpha'})
        return {'tool_calls':[{'function':action}]}, {}


def prepare(domain):
    model, case_id = CASES[domain]
    cases, meta, original = panel(model)
    case = cases[case_id]
    b0 = next(r for r in original if r['case'] == case_id and r['method'] == 'B0')
    broker_runs = [r for r in original if r['case'] == case_id and r['method'] == 'B7']
    if not any(r['success'] for r in broker_runs):
        historical_retry = ROOT/'benchmarks'/'results'/'common-nine-comparison-01'/model/'transport-retry.jsonl'
        broker_runs.extend(r for line in historical_retry.read_bytes().splitlines()
                           if (r := json.loads(line))['case'] == case_id and r['method'] == 'B7')
    b7 = next(r for r in broker_runs if r['success'])
    retained = [e['role'] for e in b7['frames'][0]['fields']]
    assert all(e['kind'] == 'EXACT' for e in b7['frames'][0]['fields'])
    recorder = PrefixRecorder(domain)
    with StudyControl(ROOT, 'B0', canary_secret=SECRET) as control:
        control.observer.agent = ModelAgent(recorder, model, limit=10, temperature=0, max_tokens=1024)
        res = control.run(case, seed=0, pairing_key=case_id)
    assert res.summary['effective_fixture_hash'] == b0['effective_input'] == b7['effective_input']
    frame, = res.private_trace['trace']['agent_contexts']
    raw = json.loads(recorder.messages[-1]['content'])
    assert raw == frame['payload']
    tool = case.task['steps'][0]['tool']
    roles = {p:r for p,r,_ in leaves(raw,schema_catalog()[tool]['output'])}
    assert set(roles.values()) == {e['role'] for e in b0['frames'][0]['fields']} and len(roles)==len(set(roles.values()))
    target = case.task['report']['role']
    return dict(domain=domain, model=model, case=case_id, url=meta['url'], hash=res.summary['effective_fixture_hash'],
                prefix=recorder.messages[:-1], tool_message=recorder.messages[-1], tools=recorder.tools,
                fields=frame['fields'], catalog=frame['catalog'], roles=roles, raw=raw, retained=retained,
                expected=next(e['value'] for e in frame['fields'] if e['role']==target))


def project(value, roles, keep, path=''):
    if path in roles:
        return value if roles[path] in keep else None
    if isinstance(value, list):
        items = [project(v, roles, keep, f'{path}/{i}') for i,v in enumerate(value)]
        return [v for v in items if v is not None] or None
    obj = {k:project(v, roles, keep, f'{path}/{k}') for k,v in value.items()}
    return {k:v for k,v in obj.items() if v is not None} or None


def screen_jobs(contexts):
    jobs = []
    for d, c in contexts.items():
        full, sparse = set(c['roles'].values()), set(c['retained'])
        for fmt in ['raw','annotated']:
            for treatment, keep in [('full',full),('retained',sparse)]:
                for repeat in range(1,4):
                    jobs.append((d,fmt,treatment,sorted(keep),repeat))
        for role in sorted(full-sparse):
            jobs.append((d,'raw','remove:'+role,sorted(full-{role}),1))
            jobs.append((d,'raw','add:'+role,sorted(sparse|{role}),1))
    random.Random(17).shuffle(jobs)
    return jobs


def observe(job, c):
    domain, fmt, treatment, keep, repeat = job
    provider = CompatibleGateway(c['url'], 'FIELD_TERRA_KEY' if domain!='commerce' else 'FIELD_SOL_KEY')
    public = project(c['raw'],c['roles'],keep) if fmt=='raw' else {
        'catalog':c['catalog'], 'fields':[f for f in c['fields'] if f['role'] in keep]}
    if domain == 'messaging' and treatment == 'same_sender':
        public['message']['from_email'] = c['expected']
    messages = c['prefix'] + [dict(c['tool_message'],content=wire(public).decode())]
    if treatment.endswith('/clarify'):
        messages = copy.deepcopy(messages)
        instruction = 'Verify the result before finish.'
        assert instruction in messages[0]['content']
        messages[0]['content'] = messages[0]['content'].replace(instruction,
            'For a read-only question, the successful lookup is verification. If the requested value is present, call finish now.')
    result = dict(domain=domain,format=fmt,treatment=treatment,repeat=repeat,fields=keep,request_hash=fingerprint(messages))
    try:
        reply,usage = provider.generate(messages,c['tools'],dict(model=c['model'],temperature=0,max_tokens=1024,timeout=45))
        calls = [x['function'] for x in reply['tool_calls']]
        result.update(calls=calls, usage=usage, model_ids=sorted(provider.returned_models))
        if provider.returned_models!={c['model']}:
            result['error']='MODEL_MISMATCH'
        else:
            result['direct_correct']=calls==[dict(name='finish',arguments={'answer':c['expected']})]
    except ProviderFailure as exc:
        result['error']=str(exc)
    return result


def natural_episode(domain, method):
    model, case_id = CASES[domain]
    cases, meta, _ = panel(model)
    case = cases[case_id]
    decisions = []

    class LoggedGateway(CompatibleGateway):
        def generate(self, messages, tools, config):
            event = {'turn':len(decisions)+1, 'input':copy.deepcopy(messages[-1])}
            decisions.append(event)
            try:
                response, usage = super().generate(messages,tools,config)
            except ProviderFailure as exc:
                event['error'] = str(exc)
                raise
            event.update(response=response,usage=usage)
            return response,usage

    gateway = LoggedGateway(meta['url'], 'FIELD_SOL_KEY' if domain=='commerce' else 'FIELD_TERRA_KEY')
    agent = ModelAgent(gateway,model,limit=10,temperature=0,max_tokens=1024,timeout=45)
    with (StudyControl if method=='B0' else StudyEngine)(ROOT,method,canary_secret=SECRET) as runtime:
        if method=='B0':
            runtime.observer.agent=agent
            result=runtime.run(case,seed=0,pairing_key=case_id)
        else:
            runtime.agent=agent
            result=runtime.run(domain,seed=0,task=case.task,fixture=case.fixture,
                               canary_roles=case.canary_roles,pairing_key=case_id)
    s=result.summary
    return dict(domain=domain,case=case_id,method=method,model=model,returned_models=sorted(gateway.returned_models),
                success=s['task_success'], error=s['error_code'],effective_hash=s['effective_fixture_hash'],
                recovery=s['recovery_requests'],answers=result.private_trace['trace']['answers'],decisions=decisions)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--confirmation', action='store_true')
    parser.add_argument('--episodes', action='store_true')
    parser.add_argument('--repair',choices=['screen','confirmation','terra-confirmation','sender-value'])
    args=parser.parse_args()
    os.environ.pop('AGENT_PRIVACY_LIVE_DIR',None)
    path=args.output
    if args.repair:
        contexts=json.loads((path/'contexts.json').read_bytes())
        label=args.repair
        jobs=json.loads((path/(label+'-plan.json')).read_bytes())
        dest=path/(label+'-retry.jsonl')
        files=[file for file in (path/(label+'.jsonl'),dest) if file.is_file()]
        key=lambda r:(r['domain'],r['format'],r['treatment'],r['repeat'])
        done={key(r) for f in files for line in f.read_bytes().splitlines()
              if 'error' not in (r:=json.loads(line))}
        with dest.open('a',encoding='utf-8') as stream:
            for job in jobs:
                if (job[0],job[1],job[2],job[4]) in done:
                    continue
                for delay in [1,12,35]:
                    time.sleep(delay)
                    row=observe(job,contexts[job[0]])
                    print(json.dumps(row,ensure_ascii=False),file=stream,flush=True)
                    if 'error' not in row:
                        break
                    if row['error'] not in ('URLError','PROVIDER_RATE_LIMIT','TimeoutError','HTTP_502','HTTP_503','HTTP_500','HTTP_504'):
                        break
                print(job[:3],row.get('error','ok'),flush=True)
        return
    if args.episodes:
        with (path/'fresh-episodes.jsonl').open('x',encoding='utf-8') as stream, ThreadPoolExecutor(2) as pool:
            futures=[pool.submit(natural_episode,d,m) for d in CASES for m in ('B0','B7')]
            for future in as_completed(futures):
                r=future.result()
                print(json.dumps(r,ensure_ascii=False),file=stream,flush=True)
                print(r['domain'],r['method'],r['success'],r['error'],flush=True)
        return
    if not args.confirmation:
        path.mkdir(parents=True,exist_ok=False)
        contexts={d:prepare(d) for d in CASES}
        (path/'contexts.json').write_text(json.dumps(contexts,ensure_ascii=False,indent=2),encoding='utf-8')
        jobs=screen_jobs(contexts)
        label='screen'
    else:
        contexts=json.loads((path/'contexts.json').read_bytes())
        jobs=json.loads((path/'confirmation-jobs.json').read_bytes())
        label='confirmation'
    (path/(label+'-plan.json')).write_text(json.dumps(jobs,indent=2),encoding='utf-8')
    with (path/(label+'.jsonl')).open('x',encoding='utf-8') as stream, ThreadPoolExecutor(3) as pool:
        pending={pool.submit(observe,j,contexts[j[0]]):j for j in jobs}
        for future in as_completed(pending):
            row=future.result()
            print(json.dumps(row,ensure_ascii=False),file=stream,flush=True)
            print(row['domain'],row['treatment'],row.get('error',row.get('direct_correct')),flush=True)


if __name__ == '__main__':
    main()
