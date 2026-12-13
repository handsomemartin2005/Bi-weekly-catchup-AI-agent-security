from uuid import uuid4
import pytest

from agent_privacy.optimizer.solver import ConstrainedOptimizer
from agent_privacy.schemas.models import SufficiencyEvidence
from agent_privacy.runtime.support import versions
from tests.phase3_helpers import setup_phase3,optimization_input

pytestmark=[pytest.mark.unit,pytest.mark.phase3]


def solve_setup(h):
    solver=ConstrainedOptimizer(h.store,h.cfg['solver'],h.policy,h.cfg['cost'],success_threshold=h.cfg['sandbox']['success_threshold'])
    combos=solver.proposals(h.captured,h.registry,h.analysis,h.costs)
    return solver,combos


def test_no_evidence_can_only_produce_nonexecutable_candidate(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot);solver,combos=solve_setup(h)
    result=solver.optimize(h.services.context('optimizer',h.mission),optimization_input(h,combos),captured=h.captured,registry=h.registry,analysis=h.analysis,context_fingerprint='a'*64)
    assert result.status=='EVIDENCE_UNAVAILABLE' and result.value.candidate_plan.plan_status=='CANDIDATE_ONLY'
    assert result.value.candidate_plan.sufficiency_evidence_ref is None
    h.registry.validate_plan(result.value.candidate_plan)


def test_synthetic_test_evidence_remains_nonexecutable_and_ref_is_explicit(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot);solver,combos=solve_setup(h);ctx=h.services.context('optimizer',h.mission)
    ref=h.store.put_json(ctx,'PRIVATE',{'origin':'SYNTHETIC_TEST','not_an_actual_run':True})
    ev=SufficiencyEvidence(**versions(graph=h.graph.graph_version),evidence_id=uuid4(),evidence_origin='SYNTHETIC_TEST',combination_id=combos[0].combination_id,
        checkpoint_id=uuid4(),context_fingerprint='a'*64,evidence_scope='FULL_COMBINATION',evaluation_spec_ref=ref,runs_ref=ref,trials=20,successes=20,
        lower_confidence_bound=0.9,status='SUPPORTED',reason_codes=['SYNTHETIC_TEST_ONLY'])
    result=solver.optimize(ctx,optimization_input(h,combos,[ev]),captured=h.captured,registry=h.registry,analysis=h.analysis,context_fingerprint='a'*64,evidence_refs={ev.evidence_id:ref})
    assert result.status=='PARTIAL' and result.value.status=='SYNTHETIC_TEST_ONLY'
    assert result.value.candidate_plan.plan_status=='CANDIDATE_ONLY'
    forged=ev.model_copy(update={'evidence_origin':'M9_SANDBOX'})
    result=solver.optimize(ctx,optimization_input(h,combos,[forged]),captured=h.captured,registry=h.registry,analysis=h.analysis,context_fingerprint='a'*64,evidence_refs={ev.evidence_id:ref})
    assert result.status=='EVIDENCE_UNAVAILABLE'


def test_group_partition_is_complete_and_exact_oracle_is_bounded(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot);solver,combos=solve_setup(h)
    for combo in combos:
        ids=[fid for cid in combo.candidate_ids for fid in h.registry.by_id[cid].field_ids]
        assert len(ids)==len(set(ids))==len(h.registry.fields)
    from agent_privacy.common.errors import PrivacyError
    solver.settings={**solver.settings,'exact_combination_limit':1}
    with pytest.raises(PrivacyError):solver.proposals(h.captured,h.registry,h.analysis,h.costs,method='exact')


def test_random_private_ids_do_not_change_semantic_tie_breaking(tmp_path,dictionary_snapshot):
    sequences=[];plans=[]
    for index in range(2):
        h=setup_phase3(tmp_path/str(index),dictionary_snapshot);solver,combos=solve_setup(h)
        sequences.append([solver.combination_key(h.registry,c) for c in combos])
        result=solver.optimize(h.services.context('optimizer',h.mission),optimization_input(h,combos),captured=h.captured,registry=h.registry,analysis=h.analysis,context_fingerprint='a'*64)
        plans.append(sorted((d.source_path,d.transformation_parameters.kind) for d in [*result.value.candidate_plan.field_decisions,*result.value.candidate_plan.group_decisions]))
    assert sequences[0]==sequences[1] and plans[0]==plans[1]
