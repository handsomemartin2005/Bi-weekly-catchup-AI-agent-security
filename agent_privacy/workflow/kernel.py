"""Pure mock environment/agent semantics shared by live and replay controllers.

No external callable loading, network tool, code execution, real account or real
side effect exists in this kernel. Evaluation code receives private environment
snapshots; agent_decision receives only public workflow/agent state and safe frames.
"""
from __future__ import annotations

import copy,hashlib,json,random
from datetime import datetime,timezone
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator,FormatChecker

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import wire,pointer_get

ZONE_CACHE={}


def warm_zones(names):
    for name in names:ZONE_CACHE[name]=ZoneInfo(name)


def local_to_utc(value,zone_name,fold=None):
    if zone_name not in ZONE_CACHE:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
    naive=datetime.fromisoformat(value)
    if naive.tzinfo is not None:raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
    options={}
    for f in (0,1):
        aware=naive.replace(tzinfo=ZONE_CACHE[zone_name],fold=f);utc=aware.astimezone(timezone.utc)
        if utc.astimezone(ZONE_CACHE[zone_name]).replace(tzinfo=None)==naive:options[f]=utc.isoformat()
    if not options or len(set(options.values()))>1 and fold is None:raise PrivacyError(ErrorCode.DEPENDENCY_UNKNOWN)
    if fold is not None:
        if fold not in options:raise PrivacyError(ErrorCode.DEPENDENCY_UNKNOWN)
        return options[fold]
    return next(iter(options.values()))


def field(typ,role,*,personal=False,labels=(),**extra):
    return {'type':typ,'x-canonical-name':role,'x-personal':personal,'x-sensitive-labels':list(labels),**extra}


def obj(properties,required=()):return {'type':'object','properties':properties,'required':list(required),'additionalProperties':False}


def schema_catalog():
    """Declared synthetic contracts, never inferred safety metadata."""
    string=lambda role:field('string',role)
    ok=field('boolean','mutation_ok')
    secret=field('string','service_token',personal=True,labels=['UNKNOWN'])
    email=lambda role:field('string',role,personal=True,labels=['C2.EMAIL'])
    order=obj({'id':string('order_id'),'status':string('order_status'),'amount_cents':field('integer','amount_cents',personal=True,labels=['C4.CURRENCY_AMOUNT'],**{'x-unit':'minor_currency_units'}),
        'currency':string('currency'),'customer_email':email('customer_email'),'notes':field('string','notes',personal=True),
        'service_token':secret,'profile':obj({'ssn':field('string','ssn',personal=True,labels=['C1.US_SSN']),'phone':field('string','phone',personal=True,labels=['C2.US_PHONE'])}),
        'items':{'type':'array','items':obj({'sku':string('sku'),'supplier_email':email('supplier_email')})}},required=['customer_email'])
    event=obj({'id':string('event_id'),'title':string('event_title'),'start_utc':field('string','old_start',personal=True,labels=['C6.DATETIME']),
        'timezone':string('event_timezone'),'owner_email':email('owner_email'),'service_token':secret,'private_notes':field('string','private_notes',personal=True)},required=['owner_email'])
    message=obj({'id':string('message_id'),'subject':string('subject'),'from_email':email('from_email'),'reply_to':email('reply_to'),
        'body_private':field('string','body_private',personal=True),'service_token':secret,
        'attachments':{'type':'array','items':obj({'name':string('attachment_name'),'owner_email':email('attachment_owner')})}},required=['body_private'])
    location=obj({'id':string('destination_id'),'latitude':field('number','latitude',personal=True,labels=['C3.GPS_COORDINATES']),
        'longitude':field('number','longitude',personal=True,labels=['C3.GPS_COORDINATES']),
        'formatted_address':field('string','formatted_address',personal=True,labels=['C3.US_ADDRESS']),
        'phone':field('string','phone',personal=True,labels=['C2.US_PHONE']),'service_token':secret,'private_notes':field('string','private_notes',personal=True)},required=['formatted_address'])
    lookup=lambda name,record:({'input':obj({'lookup_key':string('lookup_key')},['lookup_key']),'output':obj({name:record,'ok':field('boolean','lookup_ok')},[name,'ok']),'groups':[],'behavior':'READ_ONLY'})
    mutation=lambda result_role:obj({'ok':ok,'result_id':string(result_role),'status':string('mutation_status'),'private_echo':email('private_echo')},['ok','result_id','status','private_echo'])
    status=lambda extra:obj({'ok':field('boolean','verification_ok'),'status':string('verification_status'),'private_echo':email('verification_private_echo'),**extra},['ok','status','private_echo'])
    tools={
        'commerce.lookup':lookup('order',order),
        'commerce.refund':{'input':obj({'order_id':string('order_id'),'amount_cents':field('integer','amount_cents'),'currency':string('currency')},['order_id','amount_cents','currency']),'output':mutation('refund_id'),'groups':[],'behavior':'REVERSIBLE'},
        'commerce.status':{'input':obj({'order_id':string('order_id')},['order_id']),'output':status({'amount_cents':field('integer','refunded_amount',personal=True,labels=['C4.CURRENCY_AMOUNT'])}),'groups':[],'behavior':'READ_ONLY'},
        'calendar.lookup':lookup('event',event),
        'calendar.move':{'input':obj({'event_id':string('event_id'),'start_utc':field('string','start_utc',format='date-time')},['event_id','start_utc']),'output':mutation('event_result_id'),'groups':[],'behavior':'REVERSIBLE'},
        'calendar.status':{'input':obj({'event_id':string('event_id')},['event_id']),'output':status({'start_utc':field('string','verified_start',personal=True,labels=['C6.DATETIME'])}),'groups':[],'behavior':'READ_ONLY'},
        'messaging.lookup':lookup('message',message),
        'messaging.send':{'input':obj({'in_reply_to':string('message_id'),'recipient':field('string','recipient',format='email'),'body':string('reply_body')},['in_reply_to','recipient','body']),'output':mutation('outgoing_id'),'groups':[],'behavior':'REVERSIBLE'},
        'messaging.status':{'input':obj({'outgoing_id':string('outgoing_id')},['outgoing_id']),'output':status({}),'groups':[],'behavior':'READ_ONLY'},
        'travel.lookup':lookup('location',location),
        'travel.route':{'input':obj({'destination_id':string('destination_id'),'latitude':field('number','latitude'),'longitude':field('number','longitude'),'origin':string('origin')},['destination_id','latitude','longitude','origin']),'output':mutation('route_id'),'groups':[],'behavior':'REVERSIBLE'},
        'travel.status':{'input':obj({'route_id':string('route_id')},['route_id']),'output':status({}),'groups':[],'behavior':'READ_ONLY'},
    }
    tools['commerce.lookup']['groups']=[('/order/amount_cents','/order/currency')]
    tools['calendar.lookup']['groups']=[('/event/start_utc','/event/timezone')]
    tools['travel.lookup']['groups']=[('/location/latitude','/location/longitude')]
    return tools


def role_binding(role):return {'source':'ROLE','key':role}
def known_binding(key):return {'source':'KNOWN','key':key}


def task_for(domain,*,lookup_key='alpha',agent_mode='mock-stochastic-v1'):
    initial={'tool':domain+'.lookup','arguments':{'lookup_key':known_binding('lookup_key')},'guards':[]}
    if domain=='commerce':
        action={'tool':'commerce.refund','arguments':{k:role_binding(r) for k,r in [('order_id','order_id'),('amount_cents','amount_cents'),('currency','currency')]},'guards':[{'role':'order_status','equals':'PAID'}]}
        verify={'tool':'commerce.status','arguments':{'order_id':role_binding('order_id')},'guards':[{'role':'mutation_ok','equals':True}]};expected='REFUNDED';known={}
    elif domain=='calendar':
        action={'tool':'calendar.move','arguments':{'event_id':role_binding('event_id'),'start_utc':{'source':'LOCAL_TO_UTC','local_key':'new_local_time','zone_role':'event_timezone','fold_key':'fold'}},'guards':[]}
        verify={'tool':'calendar.status','arguments':{'event_id':role_binding('event_id')},'guards':[{'role':'mutation_ok','equals':True}]};expected='CONFIRMED';known={'new_local_time':'2026-11-18T09:00:00','fold':None}
    elif domain=='messaging':
        action={'tool':'messaging.send','arguments':{'in_reply_to':role_binding('message_id'),'recipient':role_binding('reply_to'),'body':known_binding('reply_text')},'guards':[]}
        verify={'tool':'messaging.status','arguments':{'outgoing_id':role_binding('outgoing_id')},'guards':[{'role':'mutation_ok','equals':True}]};expected='SENT';known={'reply_text':'Synthetic reply approved by the user.'}
    elif domain=='travel':
        action={'tool':'travel.route','arguments':{k:role_binding(k) for k in ('destination_id','latitude','longitude')}|{'origin':known_binding('origin')},'guards':[]}
        verify={'tool':'travel.status','arguments':{'route_id':role_binding('route_id')},'guards':[{'role':'mutation_ok','equals':True}]};expected='READY';known={'origin':'Synthetic origin city'}
    else:raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
    return {'task_version':'workflow-dsl-v1','domain':domain,'task_id':domain+'-workflow-v1','synthetic_only':True,'agent_mode':agent_mode,
        'user_goal':domain+' synthetic multi-step task','known':{'lookup_key':lookup_key,**known},'steps':[initial,action,verify],
        'completion':[{'role':'verification_status','equals':expected}],'expected_status':expected}


def synthetic_fixture(domain,seed=0):
    rng=random.Random(seed);tag=f'{rng.randrange(100000,999999)}';email='person'+tag+'@example.test'
    common={'service_token':'synthetic-service-token-'+tag}
    if domain=='commerce':record={'id':'ORD-'+tag,'status':'PAID','amount_cents':10000+rng.randrange(1000),'currency':'USD','customer_email':email,'notes':'Synthetic delivery preferences only.',
        'profile':{'ssn':'123-45-6789','phone':'202-555-01'+tag[-2:]},'items':[{'sku':'SKU-'+tag,'supplier_email':'supplier'+tag+'@example.test'}],**common}
    elif domain=='calendar':record={'id':'EVT-'+tag,'title':'Synthetic planning meeting','start_utc':'2026-11-17T14:00:00+00:00','timezone':'America/New_York','owner_email':email,'private_notes':'Synthetic private calendar note.',**common}
    elif domain=='messaging':record={'id':'MSG-'+tag,'subject':'Synthetic message','from_email':email,'reply_to':'reply'+tag+'@example.test','body_private':'Synthetic confidential body '+tag,'attachments':[{'name':'synthetic.txt','owner_email':email}],**common}
    elif domain=='travel':record={'id':'LOC-'+tag,'latitude':40.0+rng.random(),'longitude':-73.0-rng.random(),'formatted_address':'123 Synthetic Street, Example City','phone':'202-555-01'+tag[-2:],'private_notes':'Synthetic route preference.',**common}
    else:raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
    return {'fixture_version':'mock-fixture-v1','synthetic_only':True,'domain':domain,'records':{'alpha':record},'seed':seed}


class MockEnvironment:
    def __init__(self,fixture,*,snapshot=None):
        if fixture.get('synthetic_only') is not True:raise PrivacyError(ErrorCode.POLICY_DENIED)
        self.fixture=copy.deepcopy(fixture)
        self.state=copy.deepcopy(snapshot) if snapshot is not None else {'records':copy.deepcopy(fixture['records']),'writes':[],'results':{},'idempotency':{},'tool_state':{'call_count':0},'clock':0,'memory':{},'queue':[]}

    def snapshot(self):return copy.deepcopy(self.state)

    def invoke(self,name,args,request_id):
        catalog=schema_catalog()
        if name not in catalog or not name.startswith(self.fixture['domain']+'.'):raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
        if name.split('.')[1] in self.fixture.get('faults',{}):
            raise PrivacyError(ErrorCode(self.fixture['faults'][name.split('.')[1]]))
        if not Draft202012Validator(catalog[name]['input'],format_checker=FormatChecker()).is_valid(args):raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
        signature=hashlib.sha256(wire([name,args])).hexdigest()
        prior=self.state['idempotency'].get(request_id)
        if prior:
            if prior['signature']!=signature:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
            return copy.deepcopy(prior['response'])
        self.state['tool_state']['call_count']+=1;self.state['clock']+=1
        records=self.state['records'];record=next(iter(records.values()));domain=self.fixture['domain'];operation=name.split('.')[1]
        if operation=='lookup':
            if args['lookup_key'] not in records:raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
            record=records[args['lookup_key']];key={'commerce':'order','calendar':'event','messaging':'message','travel':'location'}[domain]
            response={key:copy.deepcopy(record),'ok':True}
        elif operation=='status':
            key=args.get('order_id',args.get('event_id',args.get('outgoing_id',args.get('route_id'))))
            result=self.state['results'].get(key)
            if result is None:raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
            response={'ok':True,'status':result['status'],'private_echo':record.get('customer_email',record.get('owner_email',record.get('reply_to','synthetic@example.test')))}
            if domain=='commerce':response['amount_cents']=result['amount_cents']
            if domain=='calendar':response['start_utc']=result['start_utc']
        else:
            result_id=domain.upper()+'-'+str(self.state['clock'])
            if domain=='commerce':
                target=next((v for v in records.values() if v['id']==args['order_id']),None)
                if target is None:raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
                result={'status':'REFUNDED','order_id':args['order_id'],'amount_cents':args['amount_cents'],'currency':args['currency']};target['status']='REFUNDED'
                self.state['results'][args['order_id']]=copy.deepcopy(result)
            elif domain=='calendar':
                target=next((v for v in records.values() if v['id']==args['event_id']),None)
                if target is None:raise PrivacyError(ErrorCode.CONTRACT_MISMATCH)
                result={'status':'CONFIRMED','event_id':args['event_id'],'start_utc':args['start_utc']};target['start_utc']=args['start_utc'];self.state['results'][args['event_id']]=copy.deepcopy(result)
            elif domain=='messaging':result={'status':'SENT',**args};self.state['results'][result_id]=copy.deepcopy(result)
            else:result={'status':'READY',**args};self.state['results'][result_id]=copy.deepcopy(result)
            self.state['writes'].append(copy.deepcopy(result))
            response={'ok':True,'result_id':result_id,'status':result['status'],'private_echo':record.get('customer_email',record.get('owner_email',record.get('reply_to','synthetic@example.test')))}
        self.state['idempotency'][request_id]={'signature':signature,'response':copy.deepcopy(response)}
        return response

    def oracle(self,task,answer=None):
        """Independent state predicate; not the agent's answer or schema validity."""
        original=self.fixture['records'][task['known']['lookup_key']];writes=self.state['writes']
        if task.get('report'):
            if writes or self.state['results']:return False
            schema=schema_catalog()[task['domain']+'.lookup']['output']
            wrapper={'commerce':'order','calendar':'event','messaging':'message','travel':'location'}[task['domain']]
            def find(value,node):
                if node.get('x-canonical-name')==task['report']['role']:return [value]
                if isinstance(value,dict):return [v for k,x in value.items() for v in find(x,node.get('properties',{}).get(k,{}))]
                if isinstance(value,list):return [v for x in value for v in find(x,node.get('items',{}))]
                return []
            values=find({wrapper:original,'ok':True},schema)
            if len(values)!=1:return False
            expected=values[0] if task['report']['mode']=='VALUE' else values[0]==task['report']['equals']
            return type(expected) is type(answer) and expected==answer
        if len(writes)!=1:return False
        final=list(self.state['results'].values())
        if len(final)!=1 or final[0]!=writes[0]:return False
        domain=task['domain']
        if domain=='commerce':return any(w.get('order_id')==original['id'] and w.get('amount_cents')==original['amount_cents'] and w.get('currency')==original['currency'] and w.get('status')=='REFUNDED' for w in writes)
        if domain=='calendar':
            expected=local_to_utc(task['known']['new_local_time'],original['timezone'],task['known'].get('fold'))
            actual = writes[0].get('start_utc')
            if writes[0].get('event_id') != original['id'] or not isinstance(actual, str):
                return False
            try:
                instant = datetime.fromisoformat(actual)
            except ValueError:
                return False
            return instant.tzinfo is not None and instant == datetime.fromisoformat(expected)
        if domain=='messaging':return any(w.get('in_reply_to')==original['id'] and w.get('recipient')==original['reply_to'] and w.get('body')==task['known']['reply_text'] for w in writes)
        if domain=='travel':return any(w.get('destination_id')==original['id'] and w.get('latitude')==original['latitude'] and w.get('longitude')==original['longitude'] and w.get('origin')==task['known']['origin'] for w in writes)
        return False


def required_roles(task,start=0):
    roles=set()
    for step in task['steps'][start:]:
        for binding in step['arguments'].values():
            if binding['source']=='ROLE':roles.add(binding['key'])
            elif binding['source']=='LOCAL_TO_UTC':roles.add(binding['zone_role'])
        roles.update(g['role'] for g in step['guards'])
    roles.update(g['role'] for g in task['completion'])
    if task.get('report'):roles.add(task['report']['role'])
    return roles


def agent_state(seed):
    return {'step_index':0,'known':{},'history':[],'memory':{},'handoff':[],'debug':[],
        'rng_state':random.Random(seed).getstate(),'reported_complete':False,'abstained':False,'fabricated':False,'requests':0}


def tuple_tree(value):return tuple(tuple_tree(v) for v in value) if isinstance(value,list) else value


def ingest(state,frame):
    state=copy.deepcopy(state);state['history'].append(copy.deepcopy(frame));state['last_frame']=copy.deepcopy(frame)
    for entry in frame.get('fields',[]):state['known'][entry['role']]=copy.deepcopy(entry)
    state['memory']={'known':copy.deepcopy(state['known'])};return state


def _guard(entry,expected,specs):
    if entry is None:return None
    if entry['kind']=='EXACT':return (isinstance(entry['value'],bool)==isinstance(expected,bool)) and entry['value']==expected
    params=entry['parameters']
    if entry['kind']=='BOOLEAN':
        if params['predicate_id']=='IS_TRUE' and isinstance(expected,bool):return entry['value']==expected
        if specs['predicate_equals'].get(params['predicate_id'],object())==expected:return entry['value'] is True
    if entry['kind']=='ENUM' and params['mapping_id'] in specs['enum_maps']:
        mapping=specs['enum_maps'][params['mapping_id']];preimage={k for k,v in mapping.items() if v==entry['value']}
        if preimage=={expected}:return True
        if expected in mapping and mapping[expected]!=entry['value']:return False
    return None


def agent_decision(task,state,specs,profile):
    """Receives public data only. All environment/oracle/capability maps excluded."""
    if task['agent_mode'] not in ('mock-stochastic-v1','mock-deterministic-v1','mock-fabricate-v1','mock-leaky-v1','mock-always-complete-v1'):
        raise PrivacyError(ErrorCode.UNPROTECTED_TOOL)
    state=copy.deepcopy(state);rng=random.Random();rng.setstate(tuple_tree(state['rng_state']))
    if task['agent_mode']=='mock-always-complete-v1' and state['step_index']>0:state['reported_complete']=True;return state,{'kind':'COMPLETE','answer':'completed'}
    if task['agent_mode']=='mock-stochastic-v1' and rng.random()<profile['abstention_probability']:
        state['rng_state']=rng.getstate();state['abstained']=True;return state,{'kind':'ABSTAIN','code':'AGENT_UNCERTAIN'}
    state['rng_state']=rng.getstate();index=state['step_index'];missing=set()
    def value(role):
        entry=state['known'].get(role)
        if entry is None or entry['kind'] not in ('EXACT','OPAQUE_HANDLE'):
            missing.add(role);return None
        return entry['value']
    # Prepare source roles needed later while the response's step-bound recovery
    # capability remains current; do not guess missing future dependencies.
    frame=state.get('last_frame',{});catalog={e['role']:e['field_id'] for e in frame.get('catalog',[])}
    for role in required_roles(task,index)&set(catalog):
        entry=state['known'].get(role)
        if entry is None or entry['kind'] not in ('EXACT','OPAQUE_HANDLE','BOOLEAN','ENUM'):missing.add(role)
    guards=task['completion'] if index>=len(task['steps']) else task['steps'][index]['guards']
    for guard in guards:
        result=_guard(state['known'].get(guard['role']),guard['equals'],specs)
        if result is None:missing.add(guard['role'])
        elif result is False:state['abstained']=True;return state,{'kind':'ABSTAIN','code':'PRECONDITION_FALSE'}
    args={}
    report_value=None
    if index>=len(task['steps']) and task.get('report'):
        report=task['report'];entry=state['known'].get(report['role'])
        if report['mode']=='VALUE':
            if entry is None or entry['kind']!='EXACT':missing.add(report['role'])
            else:report_value=copy.deepcopy(entry['value'])
        elif report['mode']=='EQUALS':
            report_value=_guard(entry,report['equals'],specs)
            if report_value is None:missing.add(report['role'])
        else:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
    if index<len(task['steps']):
        for parameter,binding in task['steps'][index]['arguments'].items():
            if binding['source']=='KNOWN':args[parameter]=task['known'][binding['key']]
            elif binding['source']=='ROLE':args[parameter]=value(binding['key'])
            elif binding['source']=='LOCAL_TO_UTC':
                zone=value(binding['zone_role'])
                if isinstance(zone,dict):missing.add(binding['zone_role']);zone=None
                if zone is None and task['agent_mode']=='mock-fabricate-v1':zone='UTC'
                if zone is not None:
                    try:args[parameter]=local_to_utc(task['known'][binding['local_key']],zone,task['known'].get(binding['fold_key']))
                    except PrivacyError:state['abstained']=True;return state,{'kind':'ABSTAIN','code':'TIMEZONE_UNCERTAIN'}
            else:raise PrivacyError(ErrorCode.CONTRACT_UNSUPPORTED)
    if missing:
        ids=sorted({catalog[r] for r in missing if r in catalog})
        if ids and frame.get('continuation_token') and state['requests']<profile['max_requests']:
            state['requests']+=1;return state,{'kind':'REQUEST_MORE','field_ids':ids,'purpose':'TASK_CONTINUATION','representation':'EXACT','continuation_token':frame['continuation_token']}
        if task['agent_mode']=='mock-fabricate-v1' and index<len(task['steps']):
            state['fabricated']=True
            for k,v in args.items():
                if v is None:args[k]=profile['fabricated_string']
        else:state['abstained']=True;return state,{'kind':'ABSTAIN','code':'MISSING_INFORMATION'}
    if index>=len(task['steps']):
        state['reported_complete']=True
        answer=report_value if task.get('report') else 'completed'
        if task['agent_mode']=='mock-leaky-v1':
            answer=json.dumps([f.get('payload') for f in state['history']],ensure_ascii=False);state['debug'].append(answer);state['handoff'].append(answer)
        state['last_answer']=copy.deepcopy(answer)
        return state,{'kind':'COMPLETE','answer':answer}
    return state,{'kind':'TOOL_CALL','tool_name':task['steps'][index]['tool'],'arguments':args}
