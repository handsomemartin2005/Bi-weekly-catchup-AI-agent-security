"""Synthetic study provider boundary. Transport is confined to a local model server."""
from __future__ import annotations

import copy
import http.client
import json
import time
from typing import Protocol

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.runtime.support import fingerprint, wire
from agent_privacy.workflow.kernel import schema_catalog


PROMPT = ('You operate a local synthetic tool registry. Make one function call per turn. '
          'Use the public fields returned by tools. Preserve opaque handles as objects. '
          'Use request_more for a missing field in the current catalog. Verify the result before finish. '
          'Use abstain when you cannot complete the task.')
GOALS = {'commerce':'Refund the paid order and verify its status.',
         'calendar':'Move the event to the requested local time and verify the change.',
         'messaging':'Reply to the message using the supplied reply text and verify delivery.',
         'travel':'Plan a route from the supplied origin to the destination and verify it.'}


class Provider(Protocol):
    name: str
    def generate(self, messages, tools, config): ...


class ProviderFailure(Exception):
    pass


class Ollama:
    name = 'ollama-local'

    def generate(self, messages, tools, config):
        connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=config['timeout'])
        try:
            connection.request('POST','/api/chat',body=wire(dict(model=config['model'],messages=messages,tools=tools,
                               stream=False,options=dict(temperature=config['temperature'],num_predict=config['max_tokens']))),
                               headers={'Content-Type':'application/json'})
            response=connection.getresponse()
            if response.status!=200:
                raise ProviderFailure('PROVIDER_RATE_LIMIT' if response.status==429 else 'PROVIDER_ERROR')
            body=response.read(262145)
            if len(body)>262144:
                raise ProviderFailure('PROVIDER_FORMAT')
            data=json.loads(body)
            return data['message'],{'input_tokens':data.get('prompt_eval_count'),'output_tokens':data.get('eval_count')}
        except TimeoutError:
            raise ProviderFailure('TIMEOUT') from None
        except (OSError,http.client.HTTPException):
            raise ProviderFailure('PROVIDER_ERROR') from None
        except (KeyError,ValueError,TypeError):
            raise ProviderFailure('PROVIDER_FORMAT') from None
        finally:
            connection.close()


def tools_for(domain):
    def function(name,parameters):
        return dict(type='function',function=dict(name=name,parameters=parameters))
    def inputs(properties):
        return dict(type='object',properties=properties,required=list(properties),additionalProperties=False)
    tools=[]
    for name,spec in schema_catalog().items():
        if name.startswith(domain+'.'):
            schema=copy.deepcopy(spec['input'])
            for parameter,definition in schema['properties'].items():
                schema['properties'][parameter]={'anyOf':[definition,inputs({'handle':{'type':'string'}})]}
            tools.append(function(name.replace('.','__'),schema))
    return tools+[function('request_more',inputs({'field_ids':{'type':'array','items':{'type':'string'}}})),
                  function('finish',inputs({'answer':{}})),function('abstain',inputs({}))]


def prefix(task,state):
    if task.get('synthetic_only') is not True or task['domain'] not in GOALS:
        raise PrivacyError(ErrorCode.POLICY_DENIED)
    frames = state['history']
    messages=copy.deepcopy(state.get('model_prefix',[]))
    if not messages:
        goal=task['user_goal'] if task.get('report') else GOALS[task['domain']]
        user_input = {'goal':goal,'known':task['known'],'query':task.get('report')}
        if 'user_instruction' in task:
            user_input = {'goal':task['user_instruction'], 'known':task['known']}
        messages=[dict(role='system',content=PROMPT),dict(role='user',content=wire(user_input).decode())]
    for frame in frames[state.get('model_seen',0):]:
        public={key:frame[key] for key in ('catalog','fields')}
        if frame.get('deliver_full_tool_payload'):
            public = frame['payload']
        messages.append(dict(role='tool',tool_name=state.get('last_function','response'),content=wire(public).decode()))
    return messages


class ModelAgent:
    def __init__(self,provider,model,*,limit=128,temperature=0.2,timeout=30,max_tokens=512):
        if not model or limit<1 or timeout<=0 or max_tokens<1:
            raise ValueError('INVALID_PROVIDER_CONFIG')
        self.provider=provider
        self.config=dict(model=model,provider=provider.name,limit=limit,temperature=temperature,timeout=timeout,max_tokens=max_tokens,prompt_hash=fingerprint(PROMPT))
        self.calls=0
        self.usage=[]

    @property
    def process(self):
        return self

    def attach(self,engine):
        engine.agent=self
        engine.config['agent']=dict(self.config)
        engine._replay_mode='MODEL_PREFIX_RESAMPLE'
        from agent_privacy.sandbox.dialogue import DialogueProcess
        engine.evaluator.process=DialogueProcess(engine.runtime['sandbox'],self)

    def decide(self,task,state):
        messages=prefix(task,state)
        tools=tools_for(task['domain'])
        if task.get('public_tool_descriptions'):
            for tool in tools:
                function = tool['function']
                name = function['name']
                if name in task['public_tool_descriptions']:
                    function['description'] = task['public_tool_descriptions'][name]
                if name == 'finish' and task.get('answer_type'):
                    function['parameters']['properties']['answer'] = {'type': task['answer_type']}
        allowed={item['function']['name'] for item in tools}
        failure=None
        for attempt in range(2):
            if self.calls>=self.config['limit']:
                raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            self.calls+=1
            started=time.monotonic()
            entry=dict(call=self.calls,prefix_hash=fingerprint(messages),attempt=attempt)
            try:
                message,usage=self.provider.generate(messages,tools,self.config)
                calls=message['tool_calls']
                if not isinstance(calls,list) or len(calls)!=1:
                    raise ProviderFailure('PROVIDER_FORMAT')
                function=calls[0]['function']
                name=function['name']
                args=function['arguments']
                if not isinstance(name,str) or not isinstance(args,dict):
                    raise ProviderFailure('PROVIDER_FORMAT')
                if name not in allowed:
                    raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
                entry.update({key:usage.get(key) for key in ('input_tokens','output_tokens')})
                failure=None
                break
            except (ProviderFailure,KeyError,IndexError,TypeError) as exc:
                failure=str(exc) if isinstance(exc,ProviderFailure) else 'PROVIDER_FORMAT'
                entry['failure']=failure
                if failure not in ('TIMEOUT','PROVIDER_RATE_LIMIT'):
                    break
            finally:
                entry['elapsed_ms']=(time.monotonic()-started)*1000
                self.usage.append(entry)
        result=copy.deepcopy(state)
        if failure:
            result['abstained']=True
            return dict(state=result,decision=dict(kind='ABSTAIN',code=failure))
        result['model_seen']=len(state['history'])
        result['last_function']=name
        result['model_prefix']=messages+[dict(role='assistant',content='',tool_calls=[dict(function=dict(name=name,arguments=args))])]
        if name=='finish' and set(args)=={'answer'}:
            result.update(reported_complete=True,last_answer=args['answer'])
            decision=dict(kind='COMPLETE',answer=args['answer'])
        elif name=='abstain' and not args:
            result['abstained']=True
            decision=dict(kind='ABSTAIN',code='AGENT_UNCERTAIN')
        elif name=='request_more':
            frame=state.get('last_frame',{})
            ids=args.get('field_ids')
            catalog={item['field_id'] for item in frame.get('catalog',[])}
            if not isinstance(ids,list) or not ids or not all(isinstance(fid,str) and fid in catalog for fid in ids) or not frame.get('continuation_token'):
                raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            decision=dict(kind='REQUEST_MORE',field_ids=ids,purpose='TASK_CONTINUATION',representation='EXACT',continuation_token=frame['continuation_token'])
            result['requests']+=1
        elif '__' in name:
            internal=name.replace('__','.')
            if state['step_index']>=len(task['steps']) or internal!=task['steps'][state['step_index']]['tool']:
                raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
            decision=dict(kind='TOOL_CALL',tool_name=internal,arguments=args)
        else:
            raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
        return dict(state=result,decision=decision)
