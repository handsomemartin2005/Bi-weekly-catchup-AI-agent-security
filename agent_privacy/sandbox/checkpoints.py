from __future__ import annotations

from datetime import datetime,timezone
import copy
from uuid import uuid4

from agent_privacy.common.errors import ErrorCode,PrivacyError
from agent_privacy.runtime.support import fingerprint,versions
from agent_privacy.schemas.models import CheckpointManifest


class CheckpointManager:
    def __init__(self,store):self.store=store

    def create(self,ctx,*,task,fixture,environment,agent,ledger,workflow_step_id,config,virtual_wall_time,prefix_events=(),initial_seed=0):
        if ctx.principal_id!=self.store.services.sandbox:raise PrivacyError(ErrorCode.REF_DENIED)
        if fixture.get('synthetic_only') is not True or task.get('synthetic_only') is not True:raise PrivacyError(ErrorCode.POLICY_DENIED)
        state=copy.deepcopy(environment);a=copy.deepcopy(agent);rng=a.pop('rng_state');memory=a.pop('memory',{})
        tool=state.pop('tool_state');clock=state.pop('clock');queue=state.pop('queue');idempotency=state.pop('idempotency')
        readers=[self.store.services.enforcer,self.store.services.optimizer]
        def put(value):return self.store.put_json(ctx,'CHECKPOINT',value,readers=readers)
        refs={'agent_state_ref':put(a),'environment_state_ref':put(state),'tool_state_ref':put(tool),'rng_state_ref':put(rng),
            'clock_state_ref':put(clock),'memory_state_ref':put(memory),'queue_state_ref':put(queue),
            'disclosure_ledger_ref':put(ledger),'idempotency_state_ref':put(idempotency)}
        prefix=put({'task':task,'fixture':fixture,'config':config,'virtual_wall_time':virtual_wall_time,'prefix_events':list(prefix_events),'initial_seed':initial_seed})
        digest=fingerprint({'task':task,'fixture':fixture,'environment':environment,'agent':agent,'ledger':ledger,'config':config,'virtual_wall_time':virtual_wall_time,'prefix_events':list(prefix_events),'initial_seed':initial_seed})
        manifest=CheckpointManifest(**versions(graph=config['graph_version']),checkpoint_id=uuid4(),mission_id=ctx.mission_id,
            workflow_step_id=workflow_step_id,**refs,environment_version='mock-environment-v1',agent_config_hash=fingerprint(config['agent']),
            prefix_trace_ref=prefix,content_hash=digest,created_at=datetime.now(timezone.utc))
        ref=put(manifest.model_dump(mode='json'));return manifest,ref

    def restore(self,ctx,manifest):
        if manifest.mission_id!=ctx.mission_id:raise PrivacyError(ErrorCode.REF_DENIED)
        def get(ref):
            if self.store.metadata(ctx,ref).producer!=self.store.services.sandbox:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
            return self.store.get_json(ctx,ref,expected_kind='CHECKPOINT')
        agent=get(manifest.agent_state_ref);agent.update(rng_state=get(manifest.rng_state_ref),memory=get(manifest.memory_state_ref))
        environment=get(manifest.environment_state_ref);environment.update(tool_state=get(manifest.tool_state_ref),clock=get(manifest.clock_state_ref),queue=get(manifest.queue_state_ref),idempotency=get(manifest.idempotency_state_ref))
        prefix=get(manifest.prefix_trace_ref);ledger=get(manifest.disclosure_ledger_ref)
        expected=fingerprint({'task':prefix['task'],'fixture':prefix['fixture'],'environment':environment,'agent':agent,'ledger':ledger,'config':prefix['config'],'virtual_wall_time':prefix['virtual_wall_time'],'prefix_events':prefix['prefix_events'],'initial_seed':prefix['initial_seed']})
        if expected!=manifest.content_hash:raise PrivacyError(ErrorCode.INTEGRITY_MISMATCH)
        return {'checkpoint_id':str(manifest.checkpoint_id),'mission_id':str(ctx.mission_id),'task':prefix['task'],'fixture':prefix['fixture'],
            'environment':environment,'agent':agent,'ledger':ledger,'config':prefix['config'],'virtual_wall_time':prefix['virtual_wall_time'],'prefix_events':prefix['prefix_events'],'initial_seed':prefix['initial_seed']}
