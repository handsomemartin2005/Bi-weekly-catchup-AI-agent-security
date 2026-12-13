"""Run existing task families with cumulative delivered-field counts."""
import argparse
import csv
import hashlib
import json
import os
import random
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.dataset import read_dataset
from agent_privacy.experiments.model_agent import ModelAgent, ProviderFailure
from agent_privacy.experiments.runner import version_manifest
from agent_privacy.experiments.variants import StudyEngine
from agent_privacy.workflow.kernel import required_roles, schema_catalog
from scripts.run_api_transfer_pairs import Gateway, NoRedirect


class CompatibleGateway:
    name = 'configured-chat-completions'

    def __init__(self, url, key_name, request_gap=0):
        self.endpoint = url.rstrip('/')+'/chat/completions'
        self.credential = os.environ[key_name].strip()
        self.returned_models = set()
        self.gemini = 'gemini' in key_name.lower()
        self.assistant_replies = {}
        self.request_gap = request_gap

    def submit(self, body, timeout):
        request = urllib.request.Request(self.endpoint,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+self.credential})
        with urllib.request.build_opener(NoRedirect).open(request, timeout=timeout) as response:
            return json.load(response)

    def generate(self, messages, tools, config):
        history = []
        call_id = None
        for index,message in enumerate(messages):
            if message['role']=='assistant':
                call_id = 'call_'+str(index)
                func = message['tool_calls'][0]['function']
                arguments = json.dumps(func['arguments'])
                reply = self.assistant_replies.get(index)
                if reply:
                    history.append(reply)
                    call_id = reply['tool_calls'][0]['id']
                else:
                    history.append(dict(role='assistant',content=None,tool_calls=[dict(id=call_id,type='function',function=dict(name=func['name'],arguments=arguments))]))
            elif message['role']=='tool':
                history.append(dict(role='tool',tool_call_id=call_id,content=message['content']))
            else:
                history.append(message)
        body = dict(model=config['model'],messages=history,tools=tools,temperature=config['temperature'],max_tokens=config['max_tokens'])
        if self.endpoint.startswith('https://open.bigmodel.cn/') and config['model'] == 'glm-5.3':
            body['reasoning_effort'] = 'low'
        elif self.endpoint.startswith(('https://api.deepseek.com/', 'https://open.bigmodel.cn/')):
            body['thinking'] = {'type':'disabled'}
        if self.gemini:
            def public_schema(value):
                if isinstance(value,list):
                    return [public_schema(item) for item in value]
                if isinstance(value,dict):
                    return {key:public_schema(child) for key,child in value.items() if not key.startswith('x-')}
                return value
            body['tools'] = public_schema(tools)
        if self.request_gap:
            time.sleep(self.request_gap)
        try:
            reply = self.submit(body,config['timeout'])
            self.returned_models.add(reply['model'])
            message = reply['choices'][0]['message']
            if message.get('tool_calls'):
                self.assistant_replies[len(messages)] = {key:message[key] for key in
                    ('role','content','tool_calls','reasoning_content','extra_content') if key in message}
            calls = []
            for call in reply['choices'][0]['message'].get('tool_calls') or []:
                func = call['function']
                calls.append(dict(function=dict(name=func['name'],arguments=json.loads(func['arguments']))))
            usage = reply.get('usage',{})
            return dict(tool_calls=calls),dict(input_tokens=usage.get('prompt_tokens'),output_tokens=usage.get('completion_tokens'))
        except urllib.error.HTTPError as exc:
            raise ProviderFailure('PROVIDER_RATE_LIMIT' if exc.code==429 else 'HTTP_'+str(exc.code)) from None
        except (TimeoutError,OSError,ValueError,KeyError) as exc:
            raise ProviderFailure(type(exc).__name__) from None


class TaskReference(StudyControl):
    def select(self,captured,task):
        needed = required_roles(task)
        return {str(field.field_id):'EXACT' if captured.contract.canonical_names.get(field.field_id) in needed else 'WITHHELD'
                for field in captured.normalized.field_registry.fields}


def sensitivity_map():
    roles = {}
    def visit(node):
        role = node.get('x-canonical-name')
        if role:
            roles[role] = bool(node.get('x-personal') or node.get('x-sensitive-labels'))
        for child in node.get('properties',{}).values():
            visit(child)
        if 'items' in node:
            visit(node['items'])
    for name,spec in schema_catalog().items():
        roles = {}
        visit(spec['output'])
        yield name,roles


def execute(root,case,method,args,secret,*,control=None,provider=None):
    if provider is None:
        provider = Gateway() if args.vendor=='Claude' else CompatibleGateway(args.url,args.key_name,getattr(args,'request_gap',0))
    agent = ModelAgent(provider,args.model,limit=10,temperature=0,max_tokens=getattr(args,'max_tokens',256),timeout=getattr(args,'provider_timeout',45))
    cls = control or (TaskReference if method == 'task_reference' else StudyEngine if method in ('B6', 'B7') else StudyControl)
    row = dict(case=case.case_id,family=case.family_id,domain=case.domain,split=case.split,method=method,input_hash=case.input_hash)
    with cls(root,'B1' if method=='task_reference' else method,canary_secret=secret) as runtime:
        engine = runtime if cls is StudyEngine else runtime.observer
        engine.agent = agent
        if cls is StudyEngine:
            result = runtime.run(case.domain,task=case.task,fixture=case.fixture,canary_roles=case.canary_roles,pairing_key=case.case_id)
        else:
            result = runtime.run(case,pairing_key=case.case_id)
        summary = result.summary
        trace = result.private_trace['trace']
        sensitive = dict(sensitivity_map())
        frames = []
        for frame in trace['agent_contexts']:
            ordinal = int(str(frame['tool_call_id']).rsplit(':',1)[1])
            tool = case.task['steps'][ordinal]['tool']
            frames.append(dict(tool=tool,ordinal=ordinal,fields=[dict(role=e['role'],kind=e['kind'],sensitive=sensitive[tool][e['role']]) for e in frame['fields']]))
        entries = [field for frame in frames for field in frame['fields']]
        row.update(reported_complete=summary['reported_complete'], final_state_correct=summary['final_state_correct'],
                   writes=len(result.private_trace['environment']['writes']), answers=trace['answers'],
                   tool_sequence=[item['tool_name'] for item in trace['tool_arguments']])
        row.update(frames=frames,total_count=len(entries),sensitive_plaintext=sum(e['sensitive'] and e['kind']=='EXACT' for e in entries),
                   sensitive_handles=sum(e['sensitive'] and e['kind']=='OPAQUE_HANDLE' for e in entries),success=summary['task_success'],
                   error=summary['error_code'],effective_input=summary['effective_fixture_hash'],calls=agent.calls,model_ids=sorted(provider.returned_models))
        row.update(actual_m9_trials=summary['actual_m9_trials'], recovery_requests=summary['recovery_requests'],
                   usage=[{key:event.get(key) for key in ('input_tokens','output_tokens')} for event in agent.usage])
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--vendor',required=True)
    parser.add_argument('--model',required=True)
    parser.add_argument('--url')
    parser.add_argument('--key-name')
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--request-gap', type=float, default=0, help='Seconds to wait before each compatible API request')
    parser.add_argument('--max-tokens', type=int, default=256)
    parser.add_argument('--dataset', type=Path, help='Use every case of an explicit development/calibration set')
    parser.add_argument('--method', choices=('B0','B1','B2','B3','B4','B5','B6','B7','task_reference'))
    parser.add_argument('--full-baselines', action='store_true', help='Compare B0 through B7 in one batch')
    args = parser.parse_args()
    if args.full_baselines and args.method:
        parser.error('Choose either --method or --full-baselines')
    if args.vendor!='Claude' and (not args.url or not args.url.startswith('https://') or not args.key_name):
        parser.error('Configured HTTPS endpoint and key variable required')
    root = Path(__file__).resolve().parents[1]
    if args.dataset:
        cases = read_dataset(args.dataset)
        if any(c.split not in ('development','calibration') for c in cases):
            parser.error('This runner accepts development and calibration sets')
    else:
        families = {}
        for case in read_dataset(root/'artifacts/preparation/tasks.jsonl'):
            if case.split in ('development','calibration'):
                families.setdefault(case.family_id,case)
        cases = list(families.values())
    methods = [args.method] if args.method else ('B0','B1','task_reference','B7')
    if args.full_baselines:
        methods = [f'B{i}' for i in range(8)]
    jobs = [(case,method) for case in cases for method in methods]
    random.Random(17).shuffle(jobs)
    args.output.mkdir(parents=True,exist_ok=False)
    os.environ.pop('AGENT_PRIVACY_LIVE_DIR',None)
    secret = hashlib.sha256(b'synthetic paired vendor counts fixture v1').digest()
    manifest = dict(vendor=args.vendor,model=args.model,url=args.url or Gateway().url,jobs=[(case.case_id,method,case.input_hash) for case,method in jobs],
                    versions=version_manifest(root),metric='sum len(frame.fields) across delivered main-agent frames including recovery repeats',
                    sandbox='fixed mock',temperature=0,max_tokens=args.max_tokens,cap=10,selection='first stored case per development/calibration family')
    if args.vendor == 'Claude' and args.model == 'claude-opus-5-5':
        manifest.update(temperature=None, tool_choice='auto')
    if args.dataset:
        manifest.update(selection='every case of explicit dataset', dataset_sha256=hashlib.sha256(args.dataset.read_bytes()).hexdigest())
    if args.full_baselines:
        manifest.update(agent_seed=0, order_seed=17, workers=args.workers, runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if args.request_gap:
        manifest['request_gap_seconds'] = args.request_gap
    if args.model == 'glm-5.3' and args.url and args.url.startswith('https://open.bigmodel.cn/'):
        manifest['reasoning_effort'] = 'low'
    (args.output/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    with ThreadPoolExecutor(max_workers=args.workers) as pool,(args.output/'episodes.jsonl').open('x',encoding='utf-8') as stream:
        futures = {pool.submit(execute,root,case,method,args,secret):(case,method) for case,method in jobs}
        for future in as_completed(futures):
            case,method = futures[future]
            try:
                row = future.result()
            except Exception as exc:
                row = dict(case=case.case_id,family=case.family_id,method=method,input_hash=case.input_hash,success=False,
                           total_count=None,infrastructure_error=type(exc).__name__)
            print(json.dumps(row),file=stream,flush=True)
            print(case.family_id,method,row['total_count'],row.get('infrastructure_error') or row.get('error'),flush=True)


if __name__=='__main__':
    main()
