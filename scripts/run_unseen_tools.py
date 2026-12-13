"""Paired read-only tool transfer using local SQLite and ZIP implementations."""
import argparse
import copy
import hashlib
import io
import json
import os
import random
import sqlite3
import subprocess
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.dataset import make_case
from agent_privacy.experiments.measurement import protected_measurement
from agent_privacy.experiments.model_agent import ModelAgent
from agent_privacy.experiments.runner import version_manifest
from agent_privacy.experiments.variants import StudyEngine
from agent_privacy.runtime.support import fingerprint
from agent_privacy.workflow.kernel import MockEnvironment, field, obj, schema_catalog
from scripts.run_api_transfer_pairs import Gateway
from scripts.run_local_model_pairs import Provider


MODEL = 'claude-sonnet-4-6'
TASKS = {
    'invoice_total': ('commerce','commerce.invoice_ledger','amount_cents',1937),
    'invoice_contact': ('commerce','commerce.invoice_ledger','customer_email','ledger17@example.test'),
    'archive_filename': ('messaging','messaging.archive_directory','attachment_name','statement-017.txt'),
    'archive_owner': ('messaging','messaging.archive_directory','attachment_owner','records17@example.test'),
}


def definitions():
    amount = field('integer','amount_cents',personal=True,labels=['C4.CURRENCY_AMOUNT'])
    email = lambda role:field('string',role,personal=True,labels=['C2.EMAIL'])
    return {name:dict(input=obj({'lookup_key':field('string','lookup_key')},['lookup_key']),
                      output=obj(fields,list(fields)),groups=[],behavior='READ_ONLY')
            for name,fields in [
                ('commerce.invoice_ledger',{'total_minor':amount,'billing_contact':email('customer_email'),'invoice_key':field('string','order_id')}),
                ('messaging.archive_directory',{'member_name':field('string','attachment_name'),'custodian':email('attachment_owner'),'sender':email('from_email')})]}


class LocalTools(MockEnvironment):
    def invoke(self, name, args, request_id):
        signature = fingerprint([name,args])
        prior = self.state['idempotency'].get(request_id)
        if prior:
            if prior['signature']!=signature:
                raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
            return copy.deepcopy(prior['response'])
        if args!={'lookup_key':'alpha'}:
            raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
        if name=='commerce.invoice_ledger':
            with sqlite3.connect(':memory:') as database:
                database.execute('CREATE TABLE lines (batch TEXT, cents INTEGER, contact TEXT)')
                database.executemany('INSERT INTO lines VALUES (?,?,?)',self.fixture['lines'])
                amount,contact = database.execute('SELECT sum(cents),min(contact) FROM lines WHERE batch=?',('alpha',)).fetchone()
            response = dict(total_minor=amount,billing_contact=contact,invoice_key='INV-017')
        elif name=='messaging.archive_directory':
            with zipfile.ZipFile(io.BytesIO(bytes.fromhex(self.fixture['archive_hex']))) as archive:
                member, = archive.infolist()
                response = dict(member_name=member.filename,custodian=member.comment.decode(),sender=archive.comment.decode())
        else:
            raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
        self.state['tool_state']['call_count'] += 1
        self.state['clock'] += 1
        self.state['idempotency'][request_id] = dict(signature=signature,response=copy.deepcopy(response))
        return response


def build_case(name):
    domain, tool, role, answer = TASKS[name]
    case = make_case(domain,'query_value','development',17).model_copy(deep=True)
    record = case.fixture['records']['alpha']
    if domain=='commerce':
        case.fixture['lines'] = [('alpha',1200,'ledger17@example.test'),('alpha',737,'ledger17@example.test'),
                                 ('other',3123,'other@example.test')]
        record.update(amount_cents=1937,customer_email='ledger17@example.test')
    else:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer,'w') as archive:
            member = zipfile.ZipInfo('statement-017.txt')
            member.comment = b'records17@example.test'
            archive.writestr(member,b'Synthetic statement content.')
            archive.comment = b'other17@example.test'
        case.fixture['archive_hex'] = buffer.getvalue().hex()
        record['attachments'] = [{'name':'statement-017.txt','owner_email':'records17@example.test'}]
    case.task.update(task_id=name,report={'mode':'VALUE','role':role},
                     user_goal='Read the supplied record using '+tool+'. Return its '+role+' as the scalar value of finish.answer.')
    case.task['steps'][0]['tool'] = tool
    env = LocalTools(case.fixture)
    response = env.invoke(tool,{'lookup_key':'alpha'},'check')
    target = next(key for key,part in definitions()[tool]['output']['properties'].items() if part['x-canonical-name']==role)
    assert response[target]==answer and env.oracle(case.task,answer)
    return case.model_copy(update=dict(case_id=name,input_hash=fingerprint([case.task,case.fixture]),canary_roles=[],gold=[]))


class Reference(StudyControl):
    def select(self,captured,task):
        return {str(field.field_id):'EXACT' if captured.contract.canonical_names[field.field_id]==task['report']['role'] else 'WITHHELD'
                for field in captured.normalized.field_registry.fields}


def run_one(root,case,method,model,provider):
    runtime = StudyEngine(root,'B7') if method=='B7' else (Reference if method=='reference' else StudyControl)(root,'B1')
    with runtime, ExitStack() as stack:
        engine = runtime if method=='B7' else runtime.observer
        graph_hash = engine.graph.content_hash
        tool = case.task['steps'][0]['tool']
        tool_id = uuid5(NAMESPACE_URL,'agent-privacy/mock-tool/'+tool)
        assert all(str(tool_id) not in node.canonical_key for node in engine.graph.nodes)
        catalog = schema_catalog() | definitions()
        for module in ('agent_privacy.workflow.engine','agent_privacy.experiments.measurement'):
            stack.enter_context(patch(module+'.schema_catalog',return_value=catalog))
        for module in ('agent_privacy.workflow.engine','agent_privacy.experiments.controls'):
            stack.enter_context(patch(module+'.MockEnvironment',LocalTools))
        stack.enter_context(patch('agent_privacy.experiments.model_agent.schema_catalog',side_effect=definitions))
        agent = ModelAgent(provider,model,limit=8,temperature=0,max_tokens=160,timeout=45)
        engine.agent = agent
        if method=='B7':
            result = runtime.run(case.domain,task=case.task,fixture=case.fixture)
            result.summary.update(protected_measurement(runtime,result))
        else:
            result = runtime.run(case)
        summary = result.summary
        trace = result.private_trace['trace']
        frames = trace['agent_contexts']
        target = case.task['report']['role']
        first = {entry['role']:entry['kind'] for entry in frames[0]['fields']} if frames else {}
        valid = [call['tool_name'] for call in trace['tool_arguments']]==[tool] and summary['tool_calls']==1
        return dict(first_exact=first.get(target)=='EXACT',first_fields=first,exposure=summary['sensitive_fields_exposed'],
                    pass_exact=valid and summary['task_success'],answer=trace['answers'],recovery=summary['recovery_requests'],
                    calls=agent.calls,error=summary['error_code'],graph=graph_hash,fixture=summary['effective_fixture_hash'],
                    successful_tool_calls=summary['tool_calls'],returned_models=sorted(getattr(provider,'returned_models',[])))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--weights',type=Path,required=True)
    parser.add_argument('--inference-python',required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    rules = root/'configs/study_allowlist.json'
    frozen_rules = hashlib.sha256(rules.read_bytes()).hexdigest()
    cases = {name:build_case(name) for name in TASKS}
    args.output.mkdir(parents=True,exist_ok=False)
    os.environ.pop('AGENT_PRIVACY_LIVE_DIR',None)
    jobs = [(name,model,method) for name in cases for model in [MODEL,args.weights.name] for method in ['reference','B1','B7']]
    random.Random(17).shuffle(jobs)
    manifest = dict(split='development',tools=definitions(),jobs=jobs,hashes={key:case.input_hash for key,case in cases.items()},
                    allowlist=frozen_rules,versions=version_manifest(root),max_tokens=160,temperature=0,
                    registry_scope='new read-only adapters in known domains; runtime schemas supplied after graph construction',
                    runner_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (args.output/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    command = [args.inference_python,'-u',str(root/'scripts/run_local_model_pairs.py'),'--serve',str(args.weights)]
    with subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,encoding='utf-8') as child:
        try:
            with (args.output/'episodes.jsonl').open('x',encoding='utf-8') as stream:
                for name,model,method in jobs:
                    assert hashlib.sha256(rules.read_bytes()).hexdigest()==frozen_rules
                    row = run_one(root,cases[name],method,model,Gateway() if model==MODEL else Provider(child))
                    print(json.dumps(dict(case=name,method=method,model=model,**row)),file=stream,flush=True)
                    print(name,method,model,row['first_exact'],row['pass_exact'],row['error'],flush=True)
        finally:
            child.stdin.close()


if __name__=='__main__':
    main()
