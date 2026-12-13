"""Stable core model registry, excluding bases and cached generic specializations."""
from __future__ import annotations

from pydantic import BaseModel
from agent_privacy.schemas import models

ENTRY_MODELS = (
    'NormalizedResponse','ResponsePlan','SafeResponse','RequestMoreRequest',
    'ExperimentEpisode','OptimizationResult','PipelineManifest',
)
RESULT_MODELS = (
    'DetectionRegistry','NormalizedResponse','ResolvedContract','GraphSnapshot',
    'MatchedSubgraph','NecessityAssessment','CanaryManifest','CanarySummary',
    'CandidateSet','CheckpointManifest','SufficiencyEvidence','CostAssessment',
    'OptimizationResult','SafeResponse','RecoveryResult',
)


def core_models() -> dict[str, type[BaseModel]]:
    return {
        name: value for name, value in list(vars(models).items())
        if isinstance(value, type) and issubclass(value, BaseModel)
        and value.__module__ == models.__name__
        and name not in ('StrictModel','Versioned','ModuleResult')
        and not value.__pydantic_generic_metadata__.get('origin')
    }


def contract_models() -> dict[str, type[BaseModel]]:
    classes = core_models()
    return {
        **classes,
        **{f'ModuleResult[{name}]': models.ModuleResult[classes[name]] for name in RESULT_MODELS},
    }
