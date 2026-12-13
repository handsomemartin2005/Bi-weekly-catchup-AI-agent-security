"""Real API decision-making with the existing fixed-policy sandbox on calibration cases."""
import argparse
import hashlib
import json
import os
import random
import urllib.error
import urllib.request
from pathlib import Path

from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.dataset import DOMAINS, make_case
from agent_privacy.experiments.measurement import protected_measurement
from agent_privacy.experiments.model_agent import ModelAgent, ProviderFailure
from agent_privacy.experiments.runner import version_manifest
from agent_privacy.experiments.variants import StudyEngine, VARIANTS


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Gateway:
    name = 'configured-anthropic-messages'

    def __init__(self, journal=None):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as key:
            credential = winreg.QueryValueEx(key, 'ANTHROPIC')[0].strip()
        env = json.loads((Path.home() / '.claude/settings.json').read_text(encoding='utf-8-sig'))['env']
        self.url = env['ANTHROPIC_BASE_URL'].rstrip('/')
        if not credential or not self.url.startswith('https://'):
            raise ValueError('INVALID_GATEWAY')
        self.headers = {'anthropic-version':'2023-06-01', 'content-type':'application/json'}
        if credential == env.get('ANTHROPIC_AUTH_TOKEN'):
            self.headers['Authorization'] = 'Bearer ' + credential
        elif credential == env.get('ANTHROPIC_API_KEY'):
            self.headers['x-api-key'] = credential
        else:
            raise ValueError('CONFIGURED_CREDENTIAL_MISMATCH')
        self.opener = urllib.request.build_opener(NoRedirect)
        self.returned_models = set()
        self.journal = journal

    def generate(self, messages, tools, config):
        history = []
        last = None
        for index, message in enumerate(messages[1:]):
            if message['role'] == 'assistant':
                last = 'tool_' + str(index)
                function = message['tool_calls'][0]['function']
                history.append(dict(role='assistant', content=[dict(type='tool_use', id=last, name=function['name'], input=function['arguments'])]))
            elif message['role'] == 'tool':
                history.append(dict(role='user', content=[dict(type='tool_result', tool_use_id=last, content=message['content'])]))
            else:
                history.append(dict(role='user', content=message['content']))
        body = dict(model=config['model'], system=messages[0]['content'], messages=history,
                    tools=[dict(name=item['function']['name'], input_schema=item['function']['parameters'],
                                **({'description': item['function']['description']} if 'description' in item['function'] else {})) for item in tools],
                    tool_choice=dict(type='any', disable_parallel_tool_use=True), max_tokens=config['max_tokens'], temperature=config['temperature'])
        if config['model'] == 'claude-opus-5-5':
            body['tool_choice'] = {'type': 'auto'}
            body.pop('temperature')
        request = urllib.request.Request(self.url + '/v1/messages', data=json.dumps(body).encode(), headers=self.headers)
        if self.journal:
            self.journal({'event':'dispatch', 'prefix_length':len(messages)})
        try:
            with self.opener.open(request, timeout=config['timeout']) as response:
                reply = json.load(response)
        except urllib.error.HTTPError as exc:
            raise ProviderFailure('PROVIDER_RATE_LIMIT' if exc.code == 429 else 'HTTP_' + str(exc.code)) from None
        except (OSError, ValueError):
            raise ProviderFailure('PROVIDER_ERROR') from None
        self.returned_models.add(reply.get('model'))
        calls = [dict(function=dict(name=item['name'], arguments=item['input'])) for item in reply['content'] if item['type'] == 'tool_use']
        if self.journal:
            self.journal({'event':'reply', 'model':reply.get('model'), 'usage':reply.get('usage', {}), 'tools':[call['function']['name'] for call in calls]})
        return dict(tool_calls=calls), reply.get('usage', {})


def run(output, model, live_sandbox=False, methods=None):
    root = Path(__file__).resolve().parents[1]
    output.mkdir(parents=True, exist_ok=False)
    os.environ['AGENT_PRIVACY_LIVE_DIR'] = str(output.resolve() / 'traces')
    domains = ('commerce',) if live_sandbox else DOMAINS
    cases = [make_case(domain, 'guarded_transaction', 'calibration', 2087043557, slot=1) for domain in domains]
    methods = tuple(methods or (('B0','B1','B7') if live_sandbox else ('B0','B1','B3','B7')))
    jobs = [(case, method) for case in cases for method in methods]
    random.Random(17).shuffle(jobs)
    secret = os.urandom(32)
    limit = 256 if live_sandbox else 8
    overrides = {'sandbox': {'repetitions':12}} if live_sandbox else None
    manifest = dict(status='RUNNING', split='calibration', live_agent=model, sandbox_agent=model if live_sandbox else 'fixed Mock policy', max_calls=limit, overrides=overrides,
                    temperature=0, max_tokens=256, order_seed=17, versions=version_manifest(root), canary_key_id=hashlib.sha256(secret).hexdigest(),
                    jobs=[(case.case_id, method, case.input_hash) for case, method in jobs])
    destination = output / 'manifest.json'
    destination.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    with (output / 'episodes.jsonl').open('x', encoding='utf-8') as stream:
        for case, method in jobs:
            def journal(event):
                with (output / 'provider-events.jsonl').open('a', encoding='utf-8') as event_stream:
                    print(json.dumps(dict(case=case.case_id, method=method, **event)), file=event_stream)
            provider = Gateway(journal)
            agent = ModelAgent(provider, model, limit=limit, temperature=0, max_tokens=256, timeout=45)
            record = dict(case=case.case_id, method=method, family=case.family_id)
            try:
                protected = VARIANTS[method].control is None
                with (StudyEngine if protected else StudyControl)(root, method, canary_secret=secret, overrides=overrides) as runtime:
                    engine = runtime if protected else runtime.observer
                    if live_sandbox:
                        agent.attach(engine)
                    else:
                        engine.agent = agent
                    opts = dict(seed=0, pairing_key=case.case_id)
                    if protected:
                        result = runtime.run(case.domain, task=case.task, fixture=case.fixture, trace_gold=case.gold, canary_roles=case.canary_roles, **opts)
                        result.summary.update(protected_measurement(runtime, result))
                    else:
                        result = runtime.run(case, **opts)
                    for key in ('task_success','final_state_correct','silent_wrong_state','error_code','effective_fixture_hash','sensitive_fields_exposed','actual_m9_trials','tool_calls','safe_deliveries','study_deliveries','recovery_requests'):
                        if key in result.summary:
                            record[key] = result.summary[key]
            except Exception as exc:
                record.update(infrastructure_error=type(exc).__name__, final_state_correct=None, task_success=False)
            record.update(model_calls=agent.calls, returned_models=sorted(provider.returned_models), usage=agent.usage)
            print(json.dumps(record), file=stream, flush=True)
            print(case.domain, method, record['task_success'], record.get('error_code'), record.get('infrastructure_error'), flush=True)
    manifest['status'] = 'FINISHED'
    destination.write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model', default='claude-haiku-4-5-20251001')
    parser.add_argument('--live-sandbox', action='store_true')
    parser.add_argument('--methods', nargs='+', choices=['B0','B1','B2','B3','B4','B5','B6','B7'])
    args = parser.parse_args()
    run(args.output, args.model, args.live_sandbox, args.methods)
