from uuid import uuid4
import pytest

from agent_privacy.broker.reconstruction import Reconstructor,Enforcer
from agent_privacy.common.errors import PrivacyError,ErrorCode
from agent_privacy.optimizer.solver import ConstrainedOptimizer
from tests.phase3_helpers import setup_phase3,optimization_input

pytestmark=[pytest.mark.integration,pytest.mark.phase3]


def test_necessity_representation_cost_solver_joint_preview_and_closed_enforcer(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot)
    solver=ConstrainedOptimizer(h.store,h.cfg['solver'],h.policy,h.cfg['cost'],success_threshold=h.cfg['sandbox']['success_threshold'])
    combos=solver.proposals(h.captured,h.registry,h.analysis,h.costs,method='beam')
    result=solver.optimize(h.services.context('optimizer',h.mission),optimization_input(h,combos),captured=h.captured,
        registry=h.registry,analysis=h.analysis,context_fingerprint='a'*64)
    plan=result.value.candidate_plan
    h.registry.validate_plan(plan)
    renderer=Reconstructor(h.store,h.library.transform)
    candidate=renderer.rebuild(h.services.context('enforcer',h.mission),h.captured,plan)
    assert candidate.payload is not None  # May be {}, never a raw fallback.
    with pytest.raises(PrivacyError) as error:Enforcer(h.store,renderer,policy=h.policy,candidate_registry=h.registry).enforce(h.services.context('enforcer',h.mission),h.captured,plan)
    assert error.value.code==ErrorCode.EVIDENCE_UNAVAILABLE


def test_mutated_transform_parameters_do_not_match_registered_candidate(tmp_path,dictionary_snapshot):
    h=setup_phase3(tmp_path,dictionary_snapshot)
    solver=ConstrainedOptimizer(h.store,h.cfg['solver'],h.policy,h.cfg['cost'],success_threshold=h.cfg['sandbox']['success_threshold'])
    combos=solver.proposals(h.captured,h.registry,h.analysis,h.costs)
    result=solver.optimize(h.services.context('optimizer',h.mission),optimization_input(h,combos),captured=h.captured,registry=h.registry,analysis=h.analysis,context_fingerprint='a'*64)
    plan=result.value.candidate_plan
    if plan.field_decisions:
        d=plan.field_decisions[0];bad=d.model_copy(update={'candidate_id':uuid4()})
        plan=plan.model_copy(update={'field_decisions':[bad,*plan.field_decisions[1:]]})
    else:
        d=plan.group_decisions[0];plan=plan.model_copy(update={'group_decisions':[d.model_copy(update={'candidate_id':uuid4()}),*plan.group_decisions[1:]]})
    with pytest.raises(PrivacyError):h.registry.validate_plan(plan)
