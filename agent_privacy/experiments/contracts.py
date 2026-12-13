from __future__ import annotations

from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator


class StudyModel(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False,strict=True)


class GoldField(StudyModel):
    path:str
    role:str
    labels:list[str]
    sensitive:bool
    schema_required:bool
    necessity:Literal['NECESSARY','CONDITIONALLY_NECESSARY','UNNECESSARY','UNKNOWN']
    downstream_steps:list[int]
    group_paths:list[str]
    subject:str|None
    span_start:int|None
    span_end:int|None
    allowed_sinks:list[str]


class StudyCase(StudyModel):
    case_id:str
    domain:Literal['commerce','calendar','messaging','travel']
    family_id:str
    template_hash:str
    split:Literal['development','calibration','test']
    seed:int
    task:dict
    fixture:dict
    gold:list[GoldField]
    tags:list[str]
    input_hash:str
    canary_roles:list[str]

    @model_validator(mode='after')
    def synthetic_only(self):
        if self.task.get('synthetic_only') is not True or self.fixture.get('synthetic_only') is not True:raise ValueError('SYNTHETIC_ONLY')
        if self.task.get('domain')!=self.domain or self.fixture.get('domain')!=self.domain:raise ValueError('DOMAIN_MISMATCH')
        return self


class ExecutionProtocol(StudyModel):
    protocol_version:Literal['study-protocol-v1']='study-protocol-v1'
    execution_approved:Literal[True]
    dataset_hash:str=Field(pattern='^[a-f0-9]{64}$')
    implementation_hash:str=Field(pattern='^[a-f0-9]{64}$')
    configuration_hash:str=Field(pattern='^[a-f0-9]{64}$')
    repetitions:int=Field(ge=1)
    seeds:list[int]=Field(min_length=1)
    primary_metric:Literal['task_success']='task_success'
    bootstrap_samples:int=Field(ge=1000,default=2000)
    oracle_limit:int=Field(ge=1,default=256)
    compute_budget:int=Field(ge=1)

    @model_validator(mode='after')
    def valid_seeds(self):
        if len(self.seeds)!=len(set(self.seeds)):raise ValueError('DUPLICATE_SEEDS')
        return self


class CalibrationProtocol(ExecutionProtocol):
    mode:Literal['CALIBRATION']='CALIBRATION'
    thresholds_frozen:Literal[False]=False
    calibration_run_id:None=None


class FrozenProtocol(ExecutionProtocol):
    mode:Literal['CONFIRMATORY']='CONFIRMATORY'
    thresholds_frozen:Literal[True]
    calibration_run_id:str=Field(min_length=1)
