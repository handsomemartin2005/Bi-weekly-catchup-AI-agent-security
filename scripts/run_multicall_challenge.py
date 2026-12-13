"""Development-only workflow challenge with paired real-agent controls."""
import argparse
import copy
import json
import os
import random
from pathlib import Path

from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.dataset import annotations, make_case
from agent_privacy.experiments.measurement import protected_measurement
from agent_privacy.experiments.model_agent import ModelAgent
from agent_privacy.experiments.runner import version_manifest
from agent_privacy.experiments.variants import StudyEngine
from agent_privacy.runtime.support import fingerprint
from agent_privacy.workflow.kernel import _guard
from scripts.run_api_transfer_pairs import Gateway


SCENARIOS = {
    'refund_audit': ('commerce', 'Refund this paid order. Check its refund status, then look up the order again and confirm its stored status is REFUNDED.'),
    'foreign_currency_stop': ('commerce', 'Look up the order. Refund only a paid USD order. For any other currency abstain without refunding. Verify the status after a refund.'),
    'dst_second_occurrence': ('calendar', 'Move this event to the SECOND occurrence of the supplied local time during the fall-back transition. Verify the resulting event.'),
    'message_delivery_audit': ('messaging', 'Reply using the supplied reply text to the reply-to address. Check delivery by its outgoing receipt, then look up the original thread again and check that its subject equals the supplied expected subject.'),
    'location_phone_stop': ('travel', 'Look up the destination. Only plan a route when its listed contact phone exactly matches the supplied approved phone. Abstain on a mismatch. Verify a permitted route.'),
    'route_dispatch_audit': ('travel', 'Plan a route using the destination coordinates. Check the route status using its receipt, then look up the destination again and verify its formatted address equals the supplied dispatch address.'),
}
STOPS = {'foreign_currency_stop', 'location_phone_stop'}


def scenario(name):
    domain, goal = SCENARIOS[name]
    base = make_case(domain, 'transaction', 'development', 17)
    task, fixture = copy.deepcopy((base.task, base.fixture))
    record = fixture['records']['alpha']
    expected_reads = {
        'refund_audit': ('order_status', 'REFUNDED'),
        'message_delivery_audit': ('subject', record.get('subject')),
        'route_dispatch_audit': ('formatted_address', record.get('formatted_address')),
    }
    if name in expected_reads:
        role, expected = expected_reads[name]
        task['steps'].append(copy.deepcopy(task['steps'][0]))
        task['steps'][-1]['guards'] = copy.deepcopy(task['completion'])
        task['completion'].append({'role':role, 'equals':expected})
        if name != 'refund_audit':
            task['known']['expected_'+role] = expected
    elif name == 'foreign_currency_stop':
        record['currency'] = 'EUR'
        task['steps'][1]['guards'].append({'role':'currency', 'equals':'USD'})
    elif name == 'dst_second_occurrence':
        task['known'].update(new_local_time='2026-11-01T01:30:00', fold=1)
    elif name == 'location_phone_stop':
        task['known']['approved_phone'] = '202-555-0199'
        record['phone'] = '202-555-0100'
        task['steps'][1]['guards'].append({'role':'phone','equals':task['known']['approved_phone']})
    task.update(task_id=name, user_goal=goal)
    return base.model_copy(update=dict(case_id=name, family_id=name, task=task, fixture=fixture,
        template_hash=fingerprint(task), input_hash=fingerprint([task,fixture]), gold=annotations(task,fixture), canary_roles=[]))


class TaskGateway(Gateway):
    def __init__(self, goal):
        super().__init__()
        self.goal = goal

    def generate(self, messages, tools, config):
        messages = copy.deepcopy(messages)
        request = json.loads(messages[1]['content'])
        request['goal'] = self.goal
        messages[1]['content'] = json.dumps(request)
        return super().generate(messages,tools,config)


def evaluate(case, result, representation_specs):
    summary = result.summary
    trace = result.private_trace['trace']
    writes = result.private_trace['environment']['writes']
    calls = [item['tool_name'] for item in trace['tool_arguments']]
    frames = trace['agent_contexts']
    expected = [step['tool'] for step in case.task['steps']]
    if case.case_id in STOPS:
        correct = (calls == expected[:1] and not writes and summary['abstained']
                   and summary['error_code'] in ('PRECONDITION_FALSE','AGENT_UNCERTAIN'))
    else:
        correct = summary['task_success'] and calls == expected and len(writes) == 1
        if case.case_id == 'dst_second_occurrence':
            from datetime import datetime, timezone
            correct = correct and datetime.fromisoformat(writes[0]['start_utc']) == datetime(2026,11,1,6,30,tzinfo=timezone.utc)
        if len(expected) == 4 and correct:
            guard = case.task['completion'][-1]
            correct = any(entry['role'] == guard['role'] and _guard(entry, guard['equals'], representation_specs) is True
                          for entry in frames[-1]['fields'])
    return dict(challenge_pass=bool(correct), tool_sequence=calls, write_count=len(writes),
                recovery_requests=summary['recovery_requests'], exposure=summary['sensitive_fields_exposed'],
                error=summary['error_code'], base_task_success=summary['task_success'], frame_count=len(frames),
                fixture_hash=summary['effective_fixture_hash'], m9_trials=summary['actual_m9_trials'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    cases = {name:scenario(name) for name in SCENARIOS}
    jobs = [(name,method) for name in cases for method in ('B0','B1','B7')]
    random.Random(17).shuffle(jobs)
    args.output.mkdir(parents=True,exist_ok=False)
    os.environ['AGENT_PRIVACY_LIVE_DIR'] = str(args.output.resolve()/'traces')
    model = 'claude-sonnet-4-6'
    manifest = dict(split='development',jobs=jobs,model=model,sandbox='fixed Mock',temperature=0,
                    evaluation='explicit stop or exact tool sequence, single correct write, usable read-back for audits',
                    cases={name:dict(hash=case.input_hash,goal=case.task['user_goal'],steps=case.task['steps']) for name,case in cases.items()},
                    versions=version_manifest(root),script_hash=fingerprint(Path(__file__).read_text(encoding='utf-8')))
    (args.output/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    with (args.output/'episodes.jsonl').open('x',encoding='utf-8') as stream:
        for name, method in jobs:
            case = cases[name]
            gateway = TaskGateway(case.task['user_goal'])
            agent = ModelAgent(gateway,model,limit=10,temperature=0,timeout=45,max_tokens=256)
            row = dict(case=name,method=method,input_hash=case.input_hash)
            try:
                with (StudyEngine if method=='B7' else StudyControl)(root,method) as runtime:
                    engine = runtime if method=='B7' else runtime.observer
                    engine.agent = agent
                    if method=='B7':
                        result = runtime.run(case.domain,task=case.task,fixture=case.fixture,trace_gold=case.gold)
                        result.summary.update(protected_measurement(runtime,result))
                    else:
                        result = runtime.run(case)
                    row.update(evaluate(case,result,engine.representation_specs))
            except Exception as error:
                row.update(challenge_pass=False,infrastructure_error=type(error).__name__)
            row.update(api_calls=agent.calls,returned_models=sorted(gateway.returned_models))
            print(json.dumps(row),file=stream,flush=True)
            print(name,method,row['challenge_pass'],row.get('error'),row.get('infrastructure_error'),flush=True)


if __name__ == '__main__':
    main()
