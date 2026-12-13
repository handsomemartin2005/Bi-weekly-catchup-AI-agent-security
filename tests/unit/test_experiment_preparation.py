import copy,json
from dataclasses import replace
import pytest

from agent_privacy.experiments.analysis import cluster_bootstrap,paired_difference,analyze_records,failure_labels
from agent_privacy.experiments.dataset import generate_dataset,validate_dataset,make_case,write_dataset,read_dataset,DOMAINS
from agent_privacy.experiments.oracle import finite_oracle
from agent_privacy.experiments.runner import build_plan,execute_plan,validate_frozen_protocol
from agent_privacy.experiments.variants import VARIANTS,StudyEngine
from agent_privacy.workflow.kernel import agent_state,MockEnvironment,agent_decision,ingest
from agent_privacy.runtime.support import wire
from tests.runtime_helpers import ROOT

pytestmark=[pytest.mark.unit,pytest.mark.preparation]


def test_deterministic_family_splits_and_no_value_only_split(tmp_path):
    cases=generate_dataset();report=validate_dataset(cases)
    assert report['cases']==96 and report['families']==60
    assert report==validate_dataset(generate_dataset())
    assert report['dataset_hash']!=validate_dataset(generate_dataset(seed=1))['dataset_hash']
    for domain in DOMAINS:
        for split in ('development','calibration','test'):
            subset=[c for c in cases if c.domain==domain and c.split==split]
            assert any('single_step' in c.tags for c in subset) and any('multi_step' in c.tags for c in subset)
    write_dataset(cases,tmp_path/'data.jsonl');assert read_dataset(tmp_path/'data.jsonl')==cases
    bad=copy.deepcopy(cases);bad.append(bad[0].model_copy(update={'case_id':'new-id','split':'test'}))
    with pytest.raises(ValueError,match='SPLIT'):validate_dataset(bad)
    bad=copy.deepcopy(cases);bad[0].fixture['records']['alpha']['amount_cents']=1
    with pytest.raises(ValueError,match='INTEGRITY'):validate_dataset(bad)


def test_dry_run_is_paired_randomized_complete_and_cannot_execute(tmp_path):
    cases=generate_dataset(values_per_family=1,include_stress=False);plan=build_plan(ROOT,cases,seeds=[2,4])
    assert plan['job_count']==sum(c.split=='test' for c in cases)*2*(len(VARIANTS)+1)
    assert all(j['split']=='test' for j in plan['jobs'])
    assert plan['execution_started'] is False and plan['formal_experiments_run'] is False
    assert build_plan(ROOT,cases,seeds=[2,4])==plan
    first=plan['jobs'][:len(VARIANTS)+1]
    assert len({r['pairing_checkpoint_hash'] for r in first})==1
    assert {r['method'] for r in first}=={*VARIANTS,'ORACLE'}
    assert not (tmp_path/'results').exists()
    with pytest.raises(ValueError,match='EXPLICIT_EXECUTION'):execute_plan(ROOT,cases,plan,{},tmp_path/'results',canary_secret=b'x'*32)
    assert not (tmp_path/'results').exists()


def test_calibration_can_be_planned_without_prior_calibration_and_test_is_excluded():
    cases=generate_dataset(values_per_family=1);plan=build_plan(ROOT,cases,methods=['B7'],seeds=[3],study_mode='CALIBRATION')
    assert all(j['split']=='calibration' for j in plan['jobs'])
    assert plan['dataset']['cases']==12 and plan['source_dataset']['cases']==60
    protocol={'execution_approved':True,'dataset_hash':plan['dataset']['dataset_hash'],'implementation_hash':plan['versions']['implementation_hash'],
        'configuration_hash':plan['versions']['configuration_hash'],'repetitions':20,'seeds':[3],'compute_budget':plan['job_count']}
    parsed=validate_frozen_protocol(plan,protocol)
    assert parsed.mode=='CALIBRATION' and parsed.calibration_run_id is None and not parsed.thresholds_frozen
    main=build_plan(ROOT,cases,methods=['B7'],seeds=[3])
    with pytest.raises(ValueError):validate_frozen_protocol(main,protocol)


def test_oracle_never_calls_truncated_search_exact():
    evaluate=lambda ids:{'status':'SUPPORTED' if sum(ids)>=2 else 'UNSUPPORTED','cost':sum(ids),'ids':list(ids)}
    full=finite_oracle([[0,1],[0,1],[0,1]],evaluate,limit=8)
    assert full['search_kind']=='EXACT_FINITE_SPACE_EMPIRICAL' and full['coverage']==1 and full['best']['cost']==2
    partial=finite_oracle([[0,1],[0,1],[0,1]],evaluate,limit=3)
    assert partial['search_kind']=='EMPIRICAL_APPROXIMATE' and partial['evaluated']==3 and not partial['enumeration_complete']
    unknown=finite_oracle([[0]],lambda _:dict(status='INCONCLUSIVE',cost=0),limit=1)
    assert unknown['search_kind']=='EMPIRICAL_APPROXIMATE'


def test_clustered_paired_statistics_missing_and_failure_denominators():
    rows=[]
    for family,n in [('a',10),('b',1)]:
        for i in range(n):
            for method,value in [('B7',1),('B0',0)]:rows.append(dict(case_id=family+str(i),family_id=family,method=method,seed=0,pairing_checkpoint_hash=family,task_success=value))
    diff=paired_difference(rows,'B7','B0','task_success',samples=100)
    assert diff['mean']==diff['ci_lower']==diff['ci_upper']==1 and diff['families']==2 and diff['episodes']==11
    assert cluster_bootstrap([{'family_id':'a','x':1}],'x')['ci_lower'] is None
    assert cluster_bootstrap([],'x')['mean'] is None
    broken=copy.deepcopy(rows);broken[0]['pairing_checkpoint_hash']='wrong'
    with pytest.raises(ValueError,match='UNPAIRED'):paired_difference(broken,'B7','B0','task_success')
    assert analyze_records([])['status']=='NOT_RUN'
    assert 'SILENT_WRONG_STATE' in failure_labels({'reported_complete':True,'silent_wrong_state':True})
    with pytest.raises(ValueError,match='MIXED_SPLITS'):analyze_records([{**rows[0],'split':'test'},{**rows[1],'split':'calibration'}])


def test_local_oracle_gap_requires_matched_recovery_and_context():
    scope='FIRST_DECISION_FULL_SUFFIX_MATCHED_BOUNDED_RECOVERY'
    method=dict(case_id='c',family_id='f',method='B7',seed=0,split='test',pairing_checkpoint_hash='p',effective_fixture_hash='h',task_success=True,
        local_objective_scope=scope,first_decision_objective=2.5)
    oracle=dict(case_id='c',family_id='f',method='ORACLE',seed=0,split='test',pairing_checkpoint_hash='p',record_kind='ORACLE_SEARCH',
        oracle={'best':{'cost':2.0},'search_kind':'EMPIRICAL_APPROXIMATE','coverage':0.1,'oracle_scope':scope,'effective_fixture_hash':'h'})
    report=analyze_records([method,oracle],samples=10)
    assert report['oracle_gaps'][0]['gap_objective']==0.5
    oracle['oracle']['oracle_scope']='OTHER_RECOVERY_POLICY'
    with pytest.raises(ValueError,match='ORACLE_SCOPE'):analyze_records([method,oracle],samples=10)


@pytest.mark.parametrize('variant',[name for name in VARIANTS if not VARIANTS[name].control])
def test_each_treatment_changes_actual_pipeline_input_or_execution_policy(tmp_path,variant):
    from uuid import uuid4
    with StudyEngine(ROOT,variant,work_dir=tmp_path) as engine:
        case=make_case('commerce','transaction','development',0);mission=uuid4();state=agent_state(0);environment=MockEnvironment(case.fixture)
        state,decision=agent_decision(case.task,state,engine.representation_specs,engine.runtime['agent']);raw=environment.invoke(decision['tool_name'],decision['arguments'],'initial');state['step_index']+=1
        captured=engine.capture.capture(mission,'initial',engine._specs(mission)[decision['tool_name']],wire(raw));base,analysis,registry,library,costs=engine._assemble(mission,case.task,state,captured)
        v=VARIANTS[variant]
        assert engine.config['study_options']==v.__dict__
        if v.no_context:assert not any(d.confirmation_status=='CONFIRMED' for d in captured.detections.detections)
        if v.no_contract_semantics:assert not captured.contract.personal_fields and not captured.contract.groups
        if v.no_graph:assert not engine.graph.nodes
        if v.no_matching or v.no_graph:assert all(m.match_method=='UNMATCHED' for m in base.graph_match.matched_fields)
        if v.no_propagation:assert len(analysis.core.dependency_edges)<len([d for s in case.task['steps'][1:] for d in s['arguments']])*4
        if v.no_alternatives:assert {c.kind for c in registry.core.candidates}<={'EXACT','WITHHELD','DROP'}
        if v.no_sandbox:
            with pytest.raises(Exception):engine.evaluator.evaluate()
            assert engine.evaluator.process.calls==0
        if v.cold_prefix:assert engine._replay_mode=='COLD_PREFIX'
        if v.uniform_privacy:assert not engine.solver.rank_privacy
        if v.no_recovery_ranking:assert not engine.solver.rank_recovery
        if v.no_semantic_groups:
            amount=next(f.field_id for f in base.fields.fields if f.source_path=='/order/amount_cents')
            assert next(u for u in registry.units if amount in u.field_ids).field_ids==(amount,)
        if v.inferred_contract:assert captured.contract.core.contract.source=='INFERRED'
        if v.matching=='exact':assert all(m.match_method in ('TOOL_PATH_EXACT','CANONICAL_EXACT','UNMATCHED') for m in base.graph_match.matched_fields)
        if v.matching=='approximate':assert any(m.match_method=='SEMANTIC' for m in base.graph_match.matched_fields)
