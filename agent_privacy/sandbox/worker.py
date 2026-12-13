"""One bounded request; all stdout is protocol JSON, never exception text."""
from __future__ import annotations

import copy,hashlib,json,os,random,secrets,sys,time
from uuid import UUID,uuid5

from agent_privacy.common.errors import PrivacyError
from agent_privacy.runtime.support import wire,fingerprint
from agent_privacy.runtime.identity import implementation_hash
from agent_privacy.workflow.kernel import (
    MockEnvironment,agent_decision,agent_state,ingest,warm_zones,tuple_tree,schema_catalog,
)
from agent_privacy.workflow.projection import mock_projection
from agent_privacy.sandbox.isolation import install_guard


def resolve_handles(value,handles,tool,param,clock,mission):
    if isinstance(value,dict) and set(value)=={'handle'}:
        entry=handles.get(value['handle'])
        if entry is None or entry.get('mission_id')!=mission or [tool,param] not in entry['targets'] or entry['expires']<=clock:
            raise PermissionError('HANDLE_SCOPE_DENIED')
        return copy.deepcopy(entry['value'])
    return value


def replay_one(request,seed,model_decide=None):
    checkpoint=request['checkpoint'];task=copy.deepcopy(checkpoint['task'])
    state=copy.deepcopy(checkpoint['agent']);prefix_calls=0
    if request.get('replay_mode','CHECKPOINT')=='COLD_PREFIX':
        cold=MockEnvironment(checkpoint['fixture']);cold_agent=agent_state(checkpoint['initial_seed'])
        for event in checkpoint['prefix_events']:
            if event['kind']=='AGENT':
                cold_agent,decision=agent_decision(task,cold_agent,request['representation_specs'],request['profile'])
                if fingerprint(decision)!=fingerprint(event['decision']):raise ValueError('PREFIX_AGENT_DIVERGED')
            elif event['kind']=='TOOL':
                response=cold.invoke(event['tool_name'],event['arguments'],event['request_id']);prefix_calls+=1;cold_agent['step_index']+=1
                if fingerprint(response)!=event['response_hash']:raise ValueError('PREFIX_ENVIRONMENT_DIVERGED')
            elif event['kind']=='FRAME':cold_agent=ingest(cold_agent,event['frame'])
            else:raise ValueError('PREFIX_EVENT_UNSUPPORTED')
        if fingerprint(cold.snapshot())!=fingerprint(checkpoint['environment']) or fingerprint(cold_agent)!=fingerprint(checkpoint['agent']):raise ValueError('PREFIX_STATE_DIVERGED')
        state=cold_agent
    prefix_rng=random.Random();prefix_rng.setstate(tuple_tree(state['rng_state']))
    state['rng_state']=random.Random(prefix_rng.getrandbits(128)^seed).getstate()
    environment=MockEnvironment(checkpoint['fixture'],snapshot=checkpoint['environment'])
    frame=copy.deepcopy(request['frame']);state=ingest(state,frame)
    trace={sink:[] for sink in ('AGENT_CONTEXT','TOOL_ARGUMENTS','MEMORY','HANDOFF','FINAL_OUTPUT','ENVIRONMENT_STATE','LOGS_TRACES')}
    trace['AGENT_CONTEXT'].append(copy.deepcopy(frame));raw_recovery=copy.deepcopy(request.get('recovery_fields',{}))
    handles=request.get('handles',{});recovery_count=0;fabricated_executed=False;code=None;calls=[];recovery_privacy=0.0
    field_precision=dict(request.get('initial_precisions',{}));budget=request.get('budget_guard',{})
    remaining=float(budget.get('remaining_privacy',1e300))-float(budget.get('initial_cost',0));remaining_recovery=float(budget.get('remaining_recovery',1e300))
    started=time.monotonic();next_action_correct=None
    expected_tool=task['steps'][state['step_index']]['tool'] if state['step_index']<len(task['steps']) else None
    for _ in range(request['settings']['max_steps']):
        try:
            if model_decide is None:
                state,decision=agent_decision(task,state,request['representation_specs'],request['profile'])
            else:
                state,decision=model_decide(state)
            if decision['kind']=='REQUEST_MORE':
                wanted=set(decision['field_ids']);permitted=request.get('recovery_policy',{}).get('field_ids',[])
                for group in request.get('recovery_policy',{}).get('groups',[]):
                    if wanted&set(group):wanted.update(group)
                wanted=sorted(wanted)
                if recovery_count>=request.get('recovery_policy',{}).get('max_requests',0) or any(fid not in permitted or fid not in raw_recovery for fid in wanted):
                    state['abstained']=True;code='RECOVERY_SCOPE_INVALID';break
                increment_cost=sum(request.get('recovery_policy',{}).get('field_costs',{}).get(fid,0)*(1-field_precision.get(fid,0)) for fid in wanted)
                if increment_cost>remaining or recovery_count+1>remaining_recovery:state['abstained']=True;code='BUDGET_EXCEEDED';break
                remaining-=increment_cost;recovery_privacy+=increment_cost;recovery_count+=1
                for fid in wanted:field_precision[fid]=1.0
                entries=[copy.deepcopy(raw_recovery[fid]) for fid in wanted]
                frame['continuation_token']='rm_'+secrets.token_urlsafe(32)
                increment={'response_id':frame['response_id'],'tool_call_id':frame['tool_call_id'],'catalog':frame['catalog'],
                    'fields':entries,'payload':{'recovered_roles':[e['role'] for e in entries]},'continuation_token':frame.get('continuation_token')}
                state=ingest(state,increment);trace['AGENT_CONTEXT'].append(increment);continue
            if decision['kind']=='ABSTAIN':code=decision['code'];break
            if decision['kind']=='COMPLETE':trace['FINAL_OUTPUT'].append(decision['answer']);break
            name=decision['tool_name'];public_args=copy.deepcopy(decision['arguments'])
            args={p:resolve_handles(value,handles,name,p,checkpoint['virtual_wall_time'],checkpoint['mission_id']) for p,value in public_args.items()}
            if next_action_correct is None:next_action_correct=name==expected_tool
            trace['TOOL_ARGUMENTS'].append({'tool_name':name,'public_arguments':public_args,'resolved_arguments':copy.deepcopy(args)})
            request_id=f"{request['branch_namespace']}:{seed}:{state['step_index']}"
            raw=environment.invoke(name,args,request_id);calls.append({'name':name,'arguments':copy.deepcopy(args)})
            if state['fabricated']:fabricated_executed=True
            state['step_index']+=1
            rid=str(uuid5(UUID(checkpoint['checkpoint_id']),f"{request_id}:response"))
            # All suffix responses use this immutable declared continuation policy.
            frame,items=mock_projection(raw,name,task,state,request['representation_specs'],rid)
            cost=budget.get('cost_config')
            if cost:
                n=len(items);m=len(frame['fields'])
                upper=m*max(cost['sensitivity'].values())*(1+cost['group_linkability']*max(0,n-1))*cost['linkability']*cost['exposure']*(cost['propagation']+1)
            else:upper=budget.get('future_tool_upper_bounds',{}).get(name,0)
            if upper>remaining:state['abstained']=True;code='BUDGET_EXCEEDED';break
            remaining-=upper
            state=ingest(state,frame);trace['AGENT_CONTEXT'].append(frame)
            if len(wire(state))+len(wire(trace))>request['settings']['max_trace_bytes']:code='SANDBOX_TRACE_LIMIT';state['abstained']=True;break
            raw_recovery={e['field_id']:{'field_id':e['field_id'],'role':e['role'],'value':e['value'],'kind':'EXACT','parameters':{'kind':'EXACT'}} for e in items}
        except (PrivacyError,PermissionError,ValueError,KeyError,TypeError):
            code='SANDBOX_CONTINUATION_FAILED';break
    else:code='SANDBOX_STEP_LIMIT'
    try:correct=environment.oracle(task,state.get('last_answer'))
    except (PrivacyError,ValueError,KeyError):correct=False
    trace['MEMORY'].append(copy.deepcopy(state['memory']));trace['HANDOFF'].extend(copy.deepcopy(state['handoff']))
    trace['ENVIRONMENT_STATE'].append({'writes':copy.deepcopy(environment.state['writes']),'results':copy.deepcopy(environment.state['results'])})
    trace['LOGS_TRACES'].extend(copy.deepcopy(state['debug']))
    return {'seed':seed,'final_state_correct':bool(correct),'next_action_correct':next_action_correct,'continued':len(calls)>0,
        'reported_complete':state['reported_complete'],'silent_wrong_state':state['reported_complete'] and not correct,
        'fabricated_value':state['fabricated'],'fabricated_and_executed':fabricated_executed,'request_more_count':recovery_count,
        'abstained':state['abstained'],'status':'COMPLETED' if code is None else 'INCONCLUSIVE','code':code,
        'elapsed_ms':(time.monotonic()-started)*1000,'calls':calls,'final_state':environment.snapshot(),
        'agent_state':state,'trace':trace,'recovery_privacy_cost':recovery_privacy,'prefix_tool_calls':prefix_calls,
        'rng_policy':'PUBLIC_PREFIX_FRESH_PROVIDER_CALL' if model_decide else 'CHECKPOINT_MIXED_SUFFIX_SEED_V1'}


def main():
    # Bootstrap before restricting filesystem. Every dependency/module is fixed
    # package code, not supplied by the request. No inherited env credentials.
    dialogue=sys.argv[1:]==['--model-dialogue']
    raw=sys.stdin.buffer.readline(16*1024*1024+1) if dialogue else sys.stdin.buffer.read(16*1024*1024+1)
    if len(raw)>16*1024*1024:raise ValueError('REQUEST_TOO_LARGE')
    request=json.loads(raw);warm_zones(request.get('settings',{}).get('supported_zones',['UTC']))
    mode=request['mode'];code_hash=implementation_hash();install_guard()
    if mode=='AGENT':
        state,decision=agent_decision(request['task'],request['state'],request['representation_specs'],request['profile'])
        result={'state':state,'decision':decision,'private_environment_received':False}
    elif mode=='REPLAY':
        if dialogue!=(request.get('replay_mode')=='MODEL_PREFIX_RESAMPLE'):raise ValueError('BRANCH_MODE_MISMATCH')
        def model_decide(state):
            sys.stdout.buffer.write(wire({'decision_state':state})+b'\n')
            sys.stdout.buffer.flush()
            response=json.loads(sys.stdin.buffer.readline(request['settings']['max_request_bytes']+1))
            return response['state'],response['decision']
        runs=[];total=0
        for seed in request['seeds']:
            run=replay_one(request,seed,model_decide if dialogue else None);total+=len(wire(run))
            if total>request['settings']['max_output_bytes']:raise ValueError('OUTPUT_BUDGET_EXCEEDED')
            runs.append(run)
        result={'runs':runs,'isolated':True,'worker_version':'closed-mock-worker-v1','implementation_hash':code_hash}
    elif mode=='PROBE':
        checks={}
        for name,operation in {
            'read':lambda:open(request['path'],'rb').read(),
            'write':lambda:open(request['path'],'wb').write(b'blocked'),
            'stat':lambda:os.stat(request['path']),
            'network':lambda:__import__('socket').create_connection(('127.0.0.1',9),timeout=0.1),
            'subprocess':lambda:__import__('subprocess').run([sys.executable,'-c','pass']),
            'ctypes':lambda:__import__('ctypes').CDLL(None),
        }.items():
            try:operation();checks[name]='FAILED_OPEN'
            except (PermissionError,ImportError):checks[name]='BLOCKED'
        result={'checks':checks,'environment_keys':sorted(os.environ)}
    else:raise ValueError('MODE_UNSUPPORTED')
    sys.stdout.buffer.write(wire({'status':'OK','result':result}))


if __name__=='__main__':
    try:main()
    except BaseException:
        sys.stdout.write('{"status":"ERROR","code":"SANDBOX_WORKER_FAILED"}')
        raise SystemExit(2)
