"""Run development/calibration pairs with local weights and the normal Mock registry."""
import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path


def serve(weights):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(weights, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(weights, dtype=torch.float16, local_files_only=True).to('cuda').eval()
    for line in sys.stdin:
        request = json.loads(line)
        text = tokenizer.apply_chat_template(request['messages'], tools=request['tools'], tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(text, return_tensors='pt').to('cuda')
        with torch.inference_mode():
            output = model.generate(**inputs, do_sample=False, max_new_tokens=160, pad_token_id=tokenizer.eos_token_id)
        tokens = output[0, inputs.input_ids.shape[1]:]
        decoded = tokenizer.decode(tokens, skip_special_tokens=True)
        try:
            calls = [dict(function=json.loads(block)) for block in re.findall(r'<tool_call>(.*?)</tool_call>', decoded, re.S)]
        except ValueError:
            calls = []
        print(json.dumps([dict(tool_calls=calls), dict(input_tokens=inputs.input_ids.shape[1], output_tokens=len(tokens))]), flush=True)


class Provider:
    name = 'local-transformers'

    def __init__(self, child):
        self.child = child

    def generate(self, messages, tools, config):
        self.child.stdin.write(json.dumps(dict(messages=messages, tools=tools)) + chr(10))
        self.child.stdin.flush()
        return json.loads(self.child.stdout.readline())


def run(args):
    from agent_privacy.experiments.controls import StudyControl
    from agent_privacy.experiments.dataset import make_case
    from agent_privacy.experiments.measurement import protected_measurement
    from agent_privacy.experiments.model_agent import ModelAgent, PROMPT
    from agent_privacy.experiments.runner import version_manifest
    from agent_privacy.experiments.variants import StudyEngine

    root = Path(__file__).resolve().parents[1]
    args.output.mkdir(parents=True, exist_ok=False)
    os.environ['AGENT_PRIVACY_LIVE_DIR'] = str(args.output.resolve() / 'traces')
    slot = int(args.split == 'calibration')
    family = 'guarded_transaction' if slot else 'transaction'
    cases = [make_case(domain, family, args.split, 2087043557, slot=slot) for domain in args.domains]
    jobs = [(case, method) for case in cases for method in args.methods]
    random.Random(17).shuffle(jobs)
    hashes = {}
    for path in sorted(args.weights.glob('*')):
        if path.suffix in ('.safetensors', '.json'):
            with path.open('rb') as stream:
                hashes[path.name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    manifest = dict(status='RUNNING', split=args.split, model=args.weights.name, weights=hashes, versions=version_manifest(root),
                    jobs=[(case.case_id, method, case.input_hash) for case, method in jobs], agent_seed=0, order_seed=17,
                    prompt=PROMPT, limit_per_episode=args.limit, max_new_tokens=160, decode='greedy', real_model=True)
    manifest['versions']['agent_version'] = args.weights.name
    destination = args.output / 'manifest.json'
    destination.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    secret = os.urandom(32)
    cmd = [args.inference_python, '-u', str(Path(__file__).resolve()), '--serve', str(args.weights.resolve())]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding='utf-8') as child:
        try:
            with (args.output / 'episodes.jsonl').open('x', encoding='utf-8') as stream:
                for case, method in jobs:
                    agent = ModelAgent(Provider(child), args.weights.name, temperature=0, max_tokens=160, limit=args.limit)
                    record = dict(case=case.case_id, family=case.family_id, method=method, split=case.split)
                    try:
                        protected = method == 'B7'
                        with (StudyEngine if protected else StudyControl)(root, method, canary_secret=secret) as runtime:
                            agent.attach(runtime if protected else runtime.observer)
                            options = dict(seed=0, pairing_key=case.case_id)
                            if protected:
                                result = runtime.run(case.domain, task=case.task, fixture=case.fixture, canary_roles=case.canary_roles, trace_gold=case.gold, **options)
                                result.summary.update(protected_measurement(runtime, result))
                            else:
                                result = runtime.run(case, **options)
                            for key in ('task_success','final_state_correct','error_code','silent_wrong_state','sensitive_fields_exposed','sensitive_fields_exact','actual_m9_trials','tool_calls','effective_fixture_hash','safe_deliveries','study_deliveries','recovery_requests'):
                                if key in result.summary:
                                    record[key] = result.summary[key]
                    except Exception as exc:
                        record.update(infrastructure_error=type(exc).__name__, task_success=False, final_state_correct=None)
                    record.update(model_calls=agent.calls, usage=agent.usage)
                    print(json.dumps(record), file=stream, flush=True)
                    print(case.domain, method, record.get('task_success'), record.get('error_code'), record.get('infrastructure_error'), agent.calls, flush=True)
        finally:
            child.stdin.close()
    manifest['status'] = 'FINISHED'
    destination.write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--serve':
        serve(Path(sys.argv[2]))
    else:
        parser = argparse.ArgumentParser(__doc__)
        parser.add_argument('--inference-python', required=True)
        parser.add_argument('--weights', type=Path, required=True)
        parser.add_argument('--output', type=Path, required=True)
        parser.add_argument('--split', choices=['development','calibration'], required=True)
        parser.add_argument('--domains', nargs='+', choices=['commerce','calendar','messaging','travel'], required=True)
        parser.add_argument('--methods', nargs='+', choices=['B0','B1','B3','B7'], required=True)
        parser.add_argument('--limit', type=int, default=128)
        run(parser.parse_args())
