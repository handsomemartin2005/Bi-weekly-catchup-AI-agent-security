"""Durable, encrypted, atomic cumulative disclosure and scoped recovery ledger."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime,timezone
import copy,hashlib,hmac,json,math,os,secrets,sqlite3,time
from threading import RLock
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import versions,wire
from agent_privacy.schemas.models import BudgetLedger,RequestMoreRequest
from agent_privacy.schemas.validation import validate_contract_json


class DisclosureLedger:
    def __init__(self,path,store,settings,*,clock=None,precision_caps=None):
        self.path=path;self.path.parent.mkdir(parents=True,exist_ok=True);self.store=store;self.settings=settings;self.clock=clock or time.time
        self.precision_caps=precision_caps or {}
        self._key=hmac.new(store.metadata_key,b'DISCLOSURE_LEDGER_V1',hashlib.sha256).digest();self._cipher=AESGCM(self._key);self._lock=RLock();self._quotes={}
        with self._db() as db:db.execute('CREATE TABLE IF NOT EXISTS ledger (mission TEXT PRIMARY KEY,nonce BLOB,payload BLOB)')

    @contextmanager
    def _db(self):
        db=sqlite3.connect(self.path,timeout=30,isolation_level=None)
        try:yield db
        finally:db.close()

    def _scope(self,mission):return hmac.new(self._key,str(mission).encode(),hashlib.sha256).hexdigest()
    def _load(self,db,mission):
        scope=self._scope(mission);row=db.execute('SELECT nonce,payload FROM ledger WHERE mission=?',(scope,)).fetchone()
        if row is None:return {'revision':0,'privacy_spent':0.0,'recovery_spent':0.0,'request_count':0,'disclosed':{},'plans':{},'tokens':{},'requests':{},'reservations':{},'closed':False}
        try:return json.loads(self._cipher.decrypt(row[0],row[1],scope.encode()))
        except Exception:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH) from None
    def _save(self,db,mission,state):
        scope=self._scope(mission);nonce=os.urandom(12);body=self._cipher.encrypt(nonce,wire(state),scope.encode())
        db.execute('INSERT INTO ledger VALUES (?,?,?) ON CONFLICT(mission) DO UPDATE SET nonce=excluded.nonce,payload=excluded.payload',(scope,nonce,body))
    def _expire(self,state):
        for rid,entry in list(state['reservations'].items()):
            if entry['expires']<=self.clock():
                request=state['requests'].get(rid)
                if request:
                    token=state['tokens'].get(request.get('token_key'))
                    if token and token.get('reserved_by')==rid:token['reserved_by']=None
                state['reservations'].pop(rid);state['requests'].pop(rid,None);state['revision']+=1
    def _atomic(self,mission,operation):
        with self._lock,self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                state=self._load(db,mission);self._expire(state);result=operation(state);self._save(db,mission,state);db.execute('COMMIT');return result
            except BaseException:db.execute('ROLLBACK');raise

    def private_state(self,mission):return self._atomic(mission,lambda state:copy.deepcopy(state))

    def snapshot(self,ctx,*,graph_version=None):
        state=self.private_state(ctx.mission_id)
        readers=[self.store.services.necessity,self.store.services.optimizer,self.store.services.enforcer,self.store.services.sandbox]
        ref=self.store.put_json(ctx,'PRIVATE',{'limits':self.settings,'ledger_revision':state['revision']},readers=readers)
        return BudgetLedger(**versions(graph=graph_version),mission_id=ctx.mission_id,revision=state['revision'],request_count=state['request_count'],
            privacy_spent=float(state['privacy_spent']),recovery_spent=float(state['recovery_spent']),
            reserved_privacy=sum(r['privacy'] for r in state['reservations'].values()),reserved_recovery=sum(r['interaction'] for r in state['reservations'].values()),
            limits_ref=ref,disclosure_ledger_ref=ref)

    def quote(self,ctx,plan,registry,costs,*,captured,request_id=None):
        if ctx.principal_id not in (self.store.services.enforcer,self.store.services.sandbox):raise PrivacyError(ErrorCode.REF_DENIED)
        cost_by_id={c.candidate_id:c.cost for c in costs.costs};exposures={}
        for d in [*plan.field_decisions,*plan.group_decisions]:
            candidate=registry.by_id[d.candidate_id];vector=cost_by_id[d.candidate_id]
            if candidate.kind in ('DROP','WITHHELD'):continue
            for fid in candidate.field_ids:
                f=registry.fields[fid];value=self.store.value(ctx,f.value_ref)
                role=captured.contract.canonical_names.get(fid,'UNKNOWN')
                # Same protected value and semantic field across successive calls
                # share a private key; role changes incur independent disclosure.
                key=hmac.new(self._key,wire([role,value]),hashlib.sha256).hexdigest()
                exposures[key]={'precision':vector.precision,'privacy':vector.privacy_score/max(1,len(candidate.field_ids)),
                    'full_privacy':vector.privacy_score/max(1,len(candidate.field_ids))/max(vector.precision,1e-12),
                    'representation':candidate.kind,'role':role,'positions':[],'length':len(str(value)),
                    'parameter_hash':hashlib.sha256(wire(candidate.transformation_parameters.model_dump(mode='json'))).hexdigest()}
                if candidate.kind=='MASKED':
                    p=candidate.transformation_parameters.prefix_count;s=candidate.transformation_parameters.suffix_count;n=len(str(value))
                    if p+s<n:exposures[key]['positions']=sorted(set(range(p))|set(range(n-s,n)))
        def delta(state):
            total=0.0
            for key,new in exposures.items():
                old=state['disclosed'].get(key)
                if new['precision']>self.precision_caps.get(new['role'],1.0):raise PrivacyError(ErrorCode.POLICY_DENIED)
                if old is None:total+=new['privacy'];continue
                if new['parameter_hash'] in old.get('parameter_hashes',[old['parameter_hash']]):continue
                # The union is monotone, including a lower-precision view after
                # EXACT and overlapping/different mask slices. Merely changing
                # representations cannot reset the disclosure history.
                positions=set(old.get('positions',()))|set(new['positions'])
                composed=max(old['precision'],new['precision'],len(positions)/max(1,new['length']))
                if composed>self.precision_caps.get(new['role'],1.0):raise PrivacyError(ErrorCode.POLICY_DENIED)
                full=max(old.get('full_privacy',0),new['full_privacy'])
                accumulated=old['privacy'] if composed<=old['precision'] else max(old['privacy'],full*composed)
                new.update(precision=composed,positions=sorted(positions),full_privacy=full,privacy=accumulated)
                total+=max(0.0,new['privacy']-old['privacy'])
            return total
        state=self.private_state(ctx.mission_id);privacy=delta(state)
        self._quotes[plan.plan_id]={'mission':ctx.mission_id,'revision':state['revision'],'privacy':privacy,'interaction':1.0 if request_id else 0.0,
            'exposures':exposures,'request_id':str(request_id) if request_id else None,'signature':hashlib.sha256(plan.model_dump_json().encode()).hexdigest()}
        return privacy

    def commit_plan(self,ctx,plan,result,*,delivery_ref=None,receipt=None):
        if ctx.principal_id!=self.store.services.enforcer:raise PrivacyError(ErrorCode.REF_DENIED)
        quote=self._quotes.get(plan.plan_id)
        if quote is None or quote['mission']!=ctx.mission_id or quote['signature']!=hashlib.sha256(plan.model_dump_json().encode()).hexdigest():raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
        def commit(state):
            pid=str(plan.plan_id)
            if pid in state['plans']:return state['plans'][pid]
            if state.get('closed'):raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            if plan.budget_revision!=state['revision'] or quote['revision']!=state['revision']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            request=quote['request_id'];reserved=state['reservations'].get(request) if request else None
            if request and reserved is None:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            if request:
                if delivery_ref is None:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
                metadata=self.store.metadata(ctx,delivery_ref)
                if metadata.kind!='PRIVATE' or metadata.producer!=self.store.services.enforcer:raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            other=[r for rid,r in state['reservations'].items() if rid!=request]
            if state['privacy_spent']+quote['privacy']+sum(r['privacy'] for r in other)>self.settings['privacy_limit'] or state['recovery_spent']+quote['interaction']+sum(r['interaction'] for r in other)>self.settings['recovery_limit']:
                raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            if request and (quote['privacy']>reserved['privacy'] or quote['interaction']>reserved['interaction']):raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            state['privacy_spent']+=quote['privacy'];state['recovery_spent']+=quote['interaction']
            for key,new in quote['exposures'].items():
                old=state['disclosed'].get(key,{})
                merged={**new,'precision':max(old.get('precision',0),new['precision']),'privacy':max(old.get('privacy',0),new['privacy']),
                    'positions':sorted(set(old.get('positions',()))|set(new.get('positions',()))),
                    'parameter_hashes':sorted(set(old.get('parameter_hashes',[old['parameter_hash']] if old else []))|{new['parameter_hash']})}
                state['disclosed'][key]=merged
            state['revision']+=1;state['plans'][pid]=state['revision']
            if receipt is not None:
                if receipt.plan_id!=plan.plan_id or receipt.committed_budget_revision!=state['revision']:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
                state.setdefault('receipts',{})[str(receipt.receipt_id)]=receipt.model_dump(mode='json')
            if request:
                state['reservations'].pop(request);state['request_count']+=1;state['requests'][request].update(status='PLAN_COMMITTED',plan_id=pid,result_ref=delivery_ref)
                token_key=state['requests'][request]['token_key'];state['tokens'][token_key]['consumed']=True
            return state['revision']
        revision=self._atomic(ctx.mission_id,commit)
        self.store.audit.record(ctx,'LEDGER','DISCLOSURE_COMMIT',privacy_cost=quote['privacy'],recovery_cost=quote['interaction'])
        return revision

    def validate_receipt(self,ctx,receipt):
        saved=self.private_state(ctx.mission_id).get('receipts',{}).get(str(receipt.receipt_id))
        if saved!=receipt.model_dump(mode='json'):raise PrivacyError(ErrorCode.PLAN_INVALID)

    def issue_token(self,mission,*,tool_call_id,workflow_step_id,field_ids,purpose='TASK_CONTINUATION',representations=('EXACT',)):
        token='rm_'+secrets.token_urlsafe(32);key=hmac.new(self._key,token.encode(),hashlib.sha256).hexdigest()
        def issue(state):
            if state.get('closed'):raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            state['tokens'][key]={'tool_call_id':tool_call_id,'workflow_step_id':str(workflow_step_id),'field_ids':sorted(map(str,field_ids)),
                'purpose':purpose,'representations':list(representations),'expires':self.clock()+self.settings['token_ttl_seconds'],'issued_revision':state['revision'],'consumed':False,'reserved_by':None}
        self._atomic(mission,issue);return token

    def reserve_request(self,request: RequestMoreRequest,*,max_privacy):
        if isinstance(max_privacy,bool) or not isinstance(max_privacy,(int,float)) or not math.isfinite(max_privacy) or max_privacy<0:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
        request=validate_contract_json(RequestMoreRequest,request.model_dump_json());mission=request.mission_id;rid=str(request.request_id)
        signature=hashlib.sha256(request.model_dump_json().encode()).hexdigest();key=hmac.new(self._key,request.continuation_token.encode(),hashlib.sha256).hexdigest()
        def reserve(state):
            if state.get('closed'):raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            prior=state['requests'].get(rid)
            if prior:
                if prior['signature']!=signature:raise PrivacyError(ErrorCode.RECOVERY_TOKEN_INVALID)
                return copy.deepcopy(prior)
            token=state['tokens'].get(key)
            if token is None or token['expires']<=self.clock():raise PrivacyError(ErrorCode.RECOVERY_TOKEN_INVALID)
            if token.get('consumed') or token.get('reserved_by') not in (None,rid):raise PrivacyError(ErrorCode.RECOVERY_TOKEN_INVALID)
            if token['tool_call_id']!=request.tool_call_id or token['workflow_step_id']!=str(request.workflow_step_id) or token['purpose']!=request.purpose or request.requested_representation not in token['representations']:
                raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            if not set(map(str,request.requested_field_ids))<=set(token['field_ids']):raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            if state['request_count']+len(state['reservations'])>=self.settings['max_requests']:raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            if state['privacy_spent']+sum(r['privacy'] for r in state['reservations'].values())+max_privacy>self.settings['privacy_limit'] or state['recovery_spent']+len(state['reservations'])+1>self.settings['recovery_limit']:
                raise PrivacyError(ErrorCode.BUDGET_EXCEEDED)
            state['reservations'][rid]={'privacy':float(max_privacy),'interaction':1.0,'expires':self.clock()+self.settings['token_ttl_seconds']}
            token['reserved_by']=rid
            state['revision']+=1
            prior={'signature':signature,'status':'RESERVED','result_ref':None,'token_key':key};state['requests'][rid]=prior;return copy.deepcopy(prior)
        return self._atomic(mission,reserve)

    def finish_request(self,mission,request_id,result_ref):
        def finish(state):
            entry=state['requests'].get(str(request_id))
            if entry is None or entry['status'] not in ('PLAN_COMMITTED','COMMITTED'):raise PrivacyError(ErrorCode.RECOVERY_SCOPE_INVALID)
            if entry['result_ref']!=result_ref:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
            entry.update(status='COMMITTED',result_ref=result_ref)
        self._atomic(mission,finish)

    def release_request(self,mission,request_id):
        def release(state):
            rid=str(request_id);entry=state['requests'].get(rid)
            if entry and entry['status']=='RESERVED':
                token=state['tokens'].get(entry['token_key'])
                if token and token.get('reserved_by')==rid:token['reserved_by']=None
                state['requests'].pop(rid);state['reservations'].pop(rid,None)
                state['revision']+=1
        self._atomic(mission,release)

    def close_mission(self,mission):
        def close(state):state['closed']=True;state['tokens']={};state['reservations']={};state['revision']+=1
        self._atomic(mission,close)
