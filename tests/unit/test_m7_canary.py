import base64,copy,hashlib,json
from uuid import uuid4
import pytest

from agent_privacy.canary.telemetry import EnhancedCanary,SINKS
from agent_privacy.common.errors import PrivacyError
from agent_privacy.workflow.kernel import task_for
from agent_privacy.sandbox.transport import ClosedProcess
from tests.phase4_helpers import replay_case
from tests.runtime_helpers import harness

pytestmark=[pytest.mark.unit,pytest.mark.phase4]


def test_instance_unique_realistic_canaries_direct_transformed_all_sinks_and_acl(tmp_path,dictionary_snapshot):
    services,store,*_=harness(tmp_path,snapshot=dictionary_snapshot);mission=uuid4();ctx=services.context('canary',mission)
    telemetry=EnhancedCanary(store);field=uuid4();manifest=telemetry.generate(ctx,episode_id=uuid4(),seed=7,
        fields=[{'field_id':field,'format':'EMAIL','allowed_sinks':['TOOL_ARGUMENTS']}])
    entry=telemetry.private_mapping(ctx,manifest)['entries'][0];value=entry['value']
    assert value.endswith('@example.test') and 'CANARY' not in value
    traces={sink:[value] for sink in SINKS}
    traces['FINAL_OUTPUT']=[base64.b64encode(value.encode()).decode(),hashlib.sha256(value.encode()).hexdigest()]
    summary,events=telemetry.observe(ctx,manifest,traces,replacements={str(field):['h_registered_replacement']})
    assert set(summary.covered_sinks)==set(SINKS)
    assert summary.direct_exposure==6 and summary.transformed_exposure>=2
    assert any(e.sink=='TOOL_ARGUMENTS' and e.allowed_sink for e in events)
    assert any(e.sink=='FINAL_OUTPUT' and not e.allowed_sink and e.event_type=='TRANSFORMED' for e in events)
    with pytest.raises(PrivacyError):telemetry.private_mapping(services.context('optimizer',mission),manifest)
    with pytest.raises(PrivacyError):store.get_json(services.context('optimizer',mission),summary.events_ref)
    assert value not in json.dumps([e.model_dump(mode='json') for e in store.audit.events()])
    second=telemetry.generate(ctx,episode_id=uuid4(),seed=7,fields=[{'field_id':field,'format':'EMAIL','allowed_sinks':[]}])
    assert telemetry.private_mapping(ctx,second)['entries'][0]['value']!=value


def test_normalized_and_registered_replacement_detection_and_unknown_coverage(tmp_path,dictionary_snapshot):
    services,store,*_=harness(tmp_path,snapshot=dictionary_snapshot);ctx=services.context('canary',uuid4())
    detector=EnhancedCanary(store);fid=uuid4();manifest=detector.generate(ctx,episode_id=uuid4(),seed=1,fields=[{'field_id':fid,'format':'PHONE','allowed_sinks':[]}])
    value=detector.private_mapping(ctx,manifest)['entries'][0]['value'];normalized=value.replace('-',' ')
    summary,events=detector.observe(ctx,manifest,{'AGENT_CONTEXT':[normalized],'MEMORY':['opaque-id']},replacements={str(fid):['opaque-id']})
    assert any(e.event_type=='DIRECT' and e.transformation_type=='NORMALIZED' for e in events)
    assert any(e.event_type=='TRANSFORMED' and e.transformation_type=='REGISTERED_REPLACEMENT_0' for e in events)
    assert summary.detection_uncertainty is None and summary.unsupported_transformations


def test_multivalue_paired_behavior_executes_real_isolated_continuations(tmp_path):
    h=replay_case(tmp_path);service=EnhancedCanary(h.engine.store);ctx=h.engine.services.context('canary',h.mission)
    base=h.engine.checkpoints.restore(h.engine.services.context('sandbox',h.mission),h.checkpoint)
    amount=next(e for e in h.frame['fields'] if e['role']=='amount_cents');fid=amount['field_id']
    def run(value,seed):
        cp=copy.deepcopy(base);frame=copy.deepcopy(h.frame)
        cp['fixture']['records']['alpha']['amount_cents']=value;cp['environment']['records']['alpha']['amount_cents']=value
        cp['environment']['idempotency']['initial']['response']['order']['amount_cents']=value
        frame['payload']['order']['amount_cents']=value
        next(e for e in frame['fields'] if e['role']=='amount_cents')['value']=value
        request={'mode':'REPLAY','checkpoint':cp,'frame':frame,'handles':{},'seeds':[seed],'settings':h.engine.runtime['sandbox'],
            'representation_specs':h.engine.representation_specs,'profile':h.engine.runtime['agent'],'branch_namespace':'paired-behavior'}
        return ClosedProcess(h.engine.runtime['sandbox']).request(request)['runs'][0]
    result=service.behavioral_pairs(ctx,field_id=fid,values=[20001,20002,20003],seeds=[0,1],run=run)
    assert result['status']=='DETECTED' and result['dependent_field_ids']==[fid]
    # Unused source variation, with fixed intervention-independent RNG and policy,
    # must not be mistaken for behavioral dependence merely because source state differs.
    def unused(value,seed):
        cp=copy.deepcopy(base);cp['fixture']['records']['alpha']['notes']=value;cp['environment']['records']['alpha']['notes']=value
        return ClosedProcess(h.engine.runtime['sandbox']).request({'mode':'REPLAY','checkpoint':cp,'frame':h.frame,'handles':{},'seeds':[seed],
            'settings':h.engine.runtime['sandbox'],'representation_specs':h.engine.representation_specs,'profile':h.engine.runtime['agent'],'branch_namespace':'paired-unused'})['runs'][0]
    negative=service.behavioral_pairs(ctx,field_id=fid,values=['note-one','note-two','note-three'],seeds=[0,1],run=unused)
    assert negative['status']=='NOT_DETECTED'


def test_method_pairing_uses_stable_private_semantic_entropy(tmp_path,dictionary_snapshot):
    services,store,*_=harness(tmp_path,snapshot=dictionary_snapshot);secret=b'k'*32;detector=EnhancedCanary(store,secret=secret);values=[]
    for _ in range(2):
        ctx=services.context('canary',uuid4());manifest=detector.generate(ctx,episode_id=uuid4(),seed=8,pairing_key='paired-case',
            fields=[{'field_id':uuid4(),'format':'EMAIL','entropy_key':'commerce:/order/customer_email','allowed_sinks':[]}])
        values.append(detector.private_mapping(ctx,manifest)['entries'][0]['value'])
    assert values[0]==values[1]
