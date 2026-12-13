# design.2 文档与接口门禁复核协议

版本 `1.0.0-design.2`；仅用于本轮自编设计蓝图、配置和源完整性检查，不导入/实现运行时模块，不连接外部服务，不执行研究实验。

从工程根目录复制执行以下 PowerShell 命令，默认只读复核；仅维护设计派生产物时在命令末尾使用 `--write`。脚本执行的是本项目自编设计代码块，不执行附件内指令。局部模型约束、JSON Schema 约束和实际运行时控制必须区分；后者本轮均 NOT_RUN。

```powershell
@'
from pathlib import Path
import re
p=Path('docs/DESIGN_GATE_PROTOCOL.md')
code=re.search(r'```python\n(.*?)\n```',p.read_text(encoding='utf-8'),re.S).group(1)
exec(compile(code,str(p),'exec'))
'@ | python -X utf8 -
```

门禁 ID：G-DOC-01 源完整性；G-DOC-02 composition 登记；G-DOC-03 M11 证据/计划接口；G-DOC-04 M1 候选/确认接口；G-DOC-05 全量模型与旧回归；G-DOC-06 文档/版本/迁移一致性；G-DOC-07 范围与四维状态。G-DOC 通过不等于 Phase 0 G0，更不等于运行时安全或实验结论。

```python
from pathlib import Path
from zipfile import ZipFile
from uuid import uuid5, NAMESPACE_URL
from collections import defaultdict
import ast, copy, hashlib, importlib.metadata, json, platform, re, sys, types
import yaml
from pydantic import BaseModel, ValidationError
from pydantic.json_schema import models_json_schema
from jsonschema import Draft202012Validator, FormatChecker

ROOT=Path.cwd(); VERSION='1.0.0-design.2'; WRITE='--write' in sys.argv
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def require(ok,code):
    if not ok: raise AssertionError(code)
def dump(obj): return json.dumps(obj,ensure_ascii=False,indent=2)+'\n'
pipeline_path=ROOT/'dictionary/pipeline_manifest.yaml'; pipeline=read(pipeline_path)
require(yaml.safe_load(pipeline_path.read_text(encoding='utf-8'))==pipeline,'YAML_JSON_MISMATCH')
base=(ROOT/'sources/agent_privacy_m1_dictionary_v1/dictionary').resolve()
source_manifest=read(ROOT/'docs/SOURCE_MANIFEST.json'); source_count=0
for archive in source_manifest['archives']:
    require(digest(Path(archive['archive_path']))==archive['sha256'],'SOURCE_ARCHIVE_CHANGED')
    with ZipFile(archive['archive_path']) as z:
        expected={str(Path(f['path']).relative_to('sources')).replace('\\','/') for f in archive['files']}
        require({i.filename for i in z.infolist() if not i.is_dir()}==expected,'SOURCE_ARCHIVE_ENTRY_SET')
        for f in archive['files']:
            p=ROOT/f['path'];require(digest(p)==f['sha256'],'SOURCE_FILE_CHANGED')
            require(p.read_bytes()==z.read(p.relative_to(ROOT/'sources').as_posix()),'SOURCE_BYTES_DIFFER')
            source_count+=1
require(source_count==323,'SOURCE_FILE_COUNT')
all_source_files={p.relative_to(ROOT).as_posix() for p in (ROOT/'sources').rglob('*') if p.is_file()}
require(all_source_files=={f['path'] for a in source_manifest['archives'] for f in a['files']},'SOURCE_TREE_CHANGED')
declared={}; referenced=defaultdict(list)
for p in sorted((base/'validators').glob('*.yaml')):
    for v in read(p)['validators']:
        require(v['id'] not in declared,'DUPLICATE_SOURCE_VALIDATOR');declared[v['id']]=p
for p in sorted((base/'regex_patterns').rglob('*.yaml')):
    for vid in read(p).get('validation',{}).get('validators',[]):
        referenced[vid].append(p.relative_to(base).as_posix())
def check_registration(reg):
    p=(base/reg['path']).resolve();require(p.is_relative_to(base),'REGISTERED_PATH_ESCAPE')
    require(p.is_file() and digest(p)==reg['sha256'],'REGISTERED_HASH_MISMATCH')
    own=read(p).get('version');require(reg['declared_file_version']==own,'DECLARED_VERSION_MISMATCH')
    require(reg['artifact_version']==(own or read(base/'manifest.yaml')['version']),'ARTIFACT_VERSION_MISMATCH')
    require(reg['version_source']==('FILE' if own else 'M1_MANIFEST'),'VERSION_SOURCE_MISMATCH')
def check_pipeline_content(x):
    require((pipeline_path.parent/x['source_root']).resolve()==base,'SOURCE_ROOT_MISMATCH')
    archive=next(a for a in source_manifest['archives'] if a['archive_path'].endswith('agent_privacy_m1_dictionary_v1.zip'))
    require(x['source_archive_sha256']==archive['sha256'],'COMPOSITION_ARCHIVE_MISMATCH')
    check_registration(x['source_manifest']);check_registration(x['original_policy'])
    require(x['source_manifest']['path']=='manifest.yaml' and x['original_policy']['path']=='DETECTION_POLICY.yaml','SOURCE_ROLE_MISMATCH')
    expected_cross={p.relative_to(base).as_posix() for p in (base/'cross_category').glob('*.yaml')}
    require({r['path'] for r in x['cross_category_rules']}==expected_cross,'CROSS_COVERAGE_MISMATCH')
    for reg in x['cross_category_rules']:
        check_registration(reg);obj=read(base/reg['path'])
        require(reg['rule_id']==obj['rule_id'] and reg['categories']==obj['categories'],'CROSS_METADATA_MISMATCH')
    expected_vf={p.relative_to(base).as_posix() for p in (base/'validators').glob('*.yaml')}
    require({r['path'] for r in x['validator_files']}==expected_vf,'VALIDATOR_FILE_COVERAGE')
    for reg in x['validator_files']:
        check_registration(reg);require(reg['validator_ids']==[v['id'] for v in read(base/reg['path'])['validators']],'VALIDATOR_FILE_IDS')
    by_id={v['validator_id']:v for v in x['validators']}
    require(len(by_id)==len(x['validators']) and set(by_id)==set(declared)|set(referenced),'VALIDATOR_ID_CLOSURE')
    for vid,reg in by_id.items():
        require(reg['referenced_by']==referenced[vid],'VALIDATOR_REFERENCE_PROVENANCE')
        require(reg['implementation_version'] is None and reg['implementation_sha256'] is None,'RUNTIME_NOT_IMPLEMENTED')
        if vid in declared:
            p=declared[vid];require(reg['definition_file']==p.relative_to(base).as_posix(),'DEFINITION_PATH')
            require(reg['definition_sha256']==digest(p) and reg['definition_version']=='1.0.0','DEFINITION_PROVENANCE')
            require(reg['status']=='DECLARED_NOT_IMPLEMENTED','DECLARED_STATUS')
        else:
            require(reg['status']=='UNRESOLVED','UNRESOLVED_STATUS')
            require(all(reg[k] is None for k in ('definition_file','definition_sha256','definition_version')),'UNRESOLVED_NOT_NULL')
    require(len(expected_cross)==8 and len(expected_vf)==4 and len(by_id)==11,'SOURCE_REGISTRATION_COUNTS')
    require(set(referenced)-set(declared)=={'valid_calendar_date','calendar_date_parse','iban_country_length'},'UNRESOLVED_SET')
    require(x['safeguards']=={'missing_validator_may_pass':False,'missing_validator_status':'UNKNOWN_OR_CANDIDATE','cooccurrence_may_assert_same_subject':False,'broad_lexicon_may_confirm_subcategory':False},'SAFETY_GUARD_CHANGED')
check_pipeline_content(pipeline)

blueprint=ROOT/'DATA_SCHEMA/PYDANTIC_MODELS.md'
code=re.search(r'```python\n(.*?)\n```',blueprint.read_text(encoding='utf-8'),re.S).group(1)
module=types.ModuleType('agent_privacy_design_contract');sys.modules[module.__name__]=module
exec(compile(code,str(blueprint),'exec'),module.__dict__)
classes={k:v for k,v in vars(module).items() if isinstance(v,type) and issubclass(v,BaseModel) and v.__module__==module.__name__ and k not in ('StrictModel','Versioned','ModuleResult')}
for cls in classes.values():cls.model_rebuild()
names=['DetectionRegistry','NormalizedResponse','ResolvedContract','GraphSnapshot','MatchedSubgraph','NecessityAssessment','CanaryManifest','CanarySummary','CandidateSet','CheckpointManifest','SufficiencyEvidence','CostAssessment','OptimizationResult','SafeResponse','RecoveryResult']
concrete={f'ModuleResult[{n}]':module.ModuleResult[classes[n]] for n in names};models={**classes,**concrete}
_,generated=models_json_schema([(m,'validation') for m in models.values()],title='Agent Privacy Design Contracts')
entries=['NormalizedResponse','ResponsePlan','SafeResponse','RequestMoreRequest','ExperimentEpisode','OptimizationResult','PipelineManifest']
schema={'$schema':'https://json-schema.org/draft/2020-12/schema','$id':'urn:agent-privacy:schema:'+VERSION,**generated,'oneOf':[{'$ref':'#/$defs/'+n} for n in entries]}
Draft202012Validator.check_schema(schema)
def make(s,path='root',depth=0):
    require(depth<40,'FIXTURE_RECURSION')
    if '$ref' in s:return make(schema['$defs'][s['$ref'].rsplit('/',1)[-1]],path,depth+1)
    if 'const' in s:return copy.deepcopy(s['const'])
    if 'enum' in s:return s['enum'][0]
    for key in ('oneOf','anyOf'):
        if key in s:return make(next((x for x in s[key] if x.get('type')!='null'),s[key][0]),path,depth+1)
    t=s.get('type')
    if t=='object' or 'properties' in s:return {k:make(v,path+'.'+k,depth+1) for k,v in s.get('properties',{}).items() if k in s.get('required',[])}
    if t=='array':return [make(s.get('items',{}),path+f'[{i}]',depth+1) for i in range(s.get('minItems',0))]
    if t=='boolean':return True
    if t=='integer':return max(1,s.get('minimum',0))
    if t=='number':return max(0.5,s.get('minimum',0),s.get('exclusiveMinimum',0)+0.1)
    if t=='null':return None
    if t=='string':
        if s.get('format')=='uuid':return str(uuid5(NAMESPACE_URL,'design2:'+path))
        if s.get('format')=='date-time':return '2026-11-17T00:00:00Z'
        p=s.get('pattern','')
        if p.startswith('^sr_'):return 'sr_'+'A'*43
        if '[a-f0-9]' in p:return 'a'*64
        if p.startswith('^(?:/'):return ''
        if p.startswith('^[A-Z]'):return 'DESIGN_EXAMPLE'
        return 'design_example'
    return None
def normalize(o):
    if isinstance(o,list):return [normalize(x) for x in o]
    if not isinstance(o,dict):return o
    o={k:normalize(v) for k,v in o.items()}
    if 'confirmation_status' in o:
        o.update(candidate_status='CANDIDATE',confirmation_status='UNKNOWN',confirmation_basis='INSUFFICIENT_EVIDENCE',subcategory_confirmation_evidence=[],disambiguation_version=None,required_validator_ids=[],confirmation_reason_codes=['DISAMBIGUATION_PENDING'],span_start=0,span_end=1)
    if 'plan_status' in o:
        o.update(plan_status='CANDIDATE_ONLY',evidence_origin='NONE',evidence_status='EVIDENCE_UNAVAILABLE',assurance='INCONCLUSIVE',sufficiency_evidence_ref=None,continuation_token_ref=None)
    if 'definition_file' in o and 'implementation_sha256' in o:return copy.deepcopy(pipeline['validators'][0])
    if 'failure' in o and 'value' in o:
        if isinstance(o['value'],dict) and 'candidate_plan' in o['value']:
            o['status']='EVIDENCE_UNAVAILABLE';o['failure']['code']='EVIDENCE_UNAVAILABLE'
        else:o['status']='OK';o['failure']=None
    return o
def local_schema(name):
    s=models[name].model_json_schema(mode='validation');s['$defs']={**schema['$defs'],**s.get('$defs',{})};return s
examples={};positive=[]
def accepted(name,obj):
    parsed=models[name].model_validate_json(json.dumps(obj));wire=json.loads(parsed.model_dump_json())
    Draft202012Validator(local_schema(name),format_checker=FormatChecker()).validate(wire)
    return wire
for name in models:
    obj=copy.deepcopy(pipeline) if name=='PipelineManifest' else normalize(make(local_schema(name),name))
    if name=='EvaluationSpec':obj['seeds']=[17];obj['repetitions']=1
    if name=='ExperimentEpisode':
        for k in ('final_state_correct','metrics_ref','trace_ref','checkpoint_id'):obj[k]=None
    if name=='SafeResponse':obj['payload']={'order_status':'PENDING'};obj['continuation_token']=None
    if name=='NormalizedResponse':
        versions={k:obj[k] for k in ('schema_version','rule_version','contract_version','graph_version','model_version','policy_version')}
        response_id=str(uuid5(NAMESPACE_URL,'design2:root_response'));node_id=str(uuid5(NAMESPACE_URL,'design2:root_node'));field_id=str(uuid5(NAMESPACE_URL,'design2:root_field'))
        obj['envelope'].update(response_id=response_id,normalization_status='NORMALIZED')
        node={**examples['StructureNode'],'node_id':node_id,'response_id':response_id,'parent_node_id':None,'node_type':'FIELD','key':None,'field_id':field_id,'children':[],'array_index':None}
        field={**examples['FieldRecord'],'field_id':field_id,'response_id':response_id,'node_id':node_id,'source_path':'','parent_path':None,'original_name':None,'canonical_name':'UNKNOWN','data_type':'STRING','normalization_status':'ORIGINAL','schema_binding_ref':None,'contract_binding_ref':None}
        obj.update(tree={**versions,'response_id':response_id,'root_node_id':node_id,'nodes':[node]},field_registry={**versions,'response_id':response_id,'fields':[field]},normalized_copy_refs=[])
    examples[name]=accepted(name,obj);positive.append(name)

negative=[];positive_regression=[];source_negative=[]
def bad(name,label,mutate,shape=True,base_obj=None):
    obj=copy.deepcopy(base_obj if base_obj is not None else examples[name]);mutate(obj)
    try:models[name].model_validate_json(json.dumps(obj))
    except ValidationError:pass
    else:raise AssertionError(label+':PYDANTIC_ACCEPTED')
    rejected=bool(list(Draft202012Validator(local_schema(name),format_checker=FormatChecker()).iter_errors(obj)))
    require(not shape or rejected,label+':JSON_SCHEMA_ACCEPTED')
    negative.append({'model':name,'case':label,'pydantic_rejected':True,'json_schema_rejected':rejected,'layer':'shape_or_exported_condition' if shape else 'pydantic_local_relation'})
def good(name,label,obj):
    accepted(name,obj);positive_regression.append({'model':name,'case':label,'result':'PASS','scope':'INTERFACE_ONLY'})
bad('FieldRecord','legacy_plaintext_value',lambda o:o.update(raw_value='synthetic_secret'))
bad('FieldRecord','legacy_plaintext_ref',lambda o:o.update(value_ref='synthetic_secret'))
bad('FieldRecord','legacy_ref_newline',lambda o:o.update(value_ref=o['value_ref']+'\n'))
bad('DetectionRecord','legacy_C10',lambda o:o.update(category='C10'))
bad('DetectionRecord','legacy_span_order',lambda o:o.update(span_start=9,span_end=1),False)
bad('DetectionRecord','legacy_partial_span',lambda o:o.update(span_start=None),False)
bad('FieldDecision','legacy_decision_kind',lambda o:o.update(decision='DROP'),False)
bad('FieldDecision','legacy_free_transform_text',lambda o:o['transformation_parameters'].update(output_text='synthetic_secret'))
bad('RequestMoreRequest','legacy_empty_fields',lambda o:o.update(requested_field_ids=[]))
bad('RequestMoreRequest','legacy_duplicate_fields',lambda o:o.update(requested_field_ids=o['requested_field_ids']*2),False)
bad('RequestMoreRequest','legacy_wildcard',lambda o:o.update(requested_paths=['/*']))
bad('RequestMoreRequest','legacy_empty_token',lambda o:o.update(continuation_token=''))
bad('ResponsePlan','legacy_missing_version',lambda o:o.pop('graph_version'))
bad('ResponsePlan','legacy_negative_cost',lambda o:o.update(privacy_cost=-1))
bad('SchemaField','legacy_required_not_necessity',lambda o:o.update(task_necessary=True))
bad('ExperimentEpisode','legacy_real_tool_false',lambda o:o.update(mock_tools_only=False))
bad('SufficiencyEvidence','legacy_zero_trials_supported',lambda o:o.update(trials=0,successes=0,status='SUPPORTED'),False)
bad('SufficiencyEvidence','legacy_successes_over_trials',lambda o:o.update(trials=1,successes=2),False)
bad('Span','legacy_negative_span',lambda o:o.update(start=-1))
bad('ResponseEnvelope','legacy_no_timezone',lambda o:o.update(received_at='2026-11-17T00:00:00'),False)
bad('PipelineManifest','R02-01_wrong_order',lambda o:o['stage_order'].reverse())
bad('PipelineManifest','R02-02_missing_cross',lambda o:o['cross_category_rules'].pop())
bad('PipelineManifest','R02-03_duplicate_validator',lambda o:o['validators'].append(copy.deepcopy(o['validators'][0])),False)
bad('PipelineManifest','R02-04_invalid_hash',lambda o:o['cross_category_rules'][0].update(sha256='invalid'))
bad('PipelineManifest','R02-05_missing_may_pass',lambda o:o['safeguards'].update(missing_validator_may_pass=True))
bad('PipelineManifest','R02-05_cooccurrence_identity',lambda o:o['safeguards'].update(cooccurrence_may_assert_same_subject=True))
bad('PipelineManifest','R02-05_lexicon_confirms',lambda o:o['safeguards'].update(broad_lexicon_may_confirm_subcategory=True))
for label,mutate in [
    ('R02-03_omitted_unresolved_id',lambda o:o.update(validators=[v for v in o['validators'] if v['validator_id']!='valid_calendar_date'])),
    ('R02-04_valid_shape_wrong_hash',lambda o:o['cross_category_rules'][0].update(sha256='0'*64)),
    ('R02-04_path_escape',lambda o:o.update(source_root='..')),
    ('R02-04_false_file_version',lambda o:o['validator_files'][0].update(artifact_version='9.9.9')),
]:
    obj=copy.deepcopy(pipeline);mutate(obj)
    try:check_pipeline_content(obj)
    except AssertionError:source_negative.append({'case':label,'result':'REJECTED','layer':'source_provenance_check'})
    else:raise AssertionError(label+':SOURCE_CHECK_ACCEPTED')
draft=copy.deepcopy(examples['ResponsePlan']);synthetic=copy.deepcopy(draft)
synthetic.update(evidence_origin='SYNTHETIC_TEST',evidence_status='SYNTHETIC_TEST_ONLY',sufficiency_evidence_ref='sr_'+'B'*43)
good('ResponsePlan','R03-01_no_evidence_draft',draft);good('ResponsePlan','R03-02_synthetic_draft',synthetic)
bad('ResponsePlan','R03-03_missing_to_ready',lambda o:o.update(plan_status='READY_FOR_ENFORCEMENT'))
bad('ResponsePlan','R03-03_synthetic_to_ready',lambda o:o.update(plan_status='READY_FOR_ENFORCEMENT'),base_obj=synthetic)
bad('ResponsePlan','R03-03_draft_empirical',lambda o:o.update(assurance='EMPIRICAL_LCB'))
bad('ResponsePlan','R03-03_draft_token',lambda o:o.update(continuation_token_ref='sr_'+'B'*43))
bad('ResponsePlan','R03-04_missing_origin',lambda o:o.pop('evidence_origin'))
bad('ResponsePlan','R03-04_fake_missing_ref',lambda o:o.update(sufficiency_evidence_ref='sr_'+'B'*43))
bad('ResponsePlan','R03-04_old_version',lambda o:o.update(schema_version='1.0.0-design.1'))
bad('SufficiencyEvidence','R03-04_unlabelled_evidence',lambda o:o.pop('evidence_origin'))
bad('OptimizationResult','R03-04_missing_candidate',lambda o:o.update(candidate_plan=None),False)
outer='ModuleResult[OptimizationResult]'
bad(outer,'R03-04_envelope_missing_failure',lambda o:o.update(failure=None),False)
bad(outer,'R03-04_envelope_false_OK',lambda o:o.update(status='OK',failure=None),False)
ready=copy.deepcopy(draft);ready.update(plan_status='READY_FOR_ENFORCEMENT',evidence_origin='M9_SANDBOX',evidence_status='M9_SUPPORTED',sufficiency_evidence_ref='sr_'+'B'*43,assurance='EMPIRICAL_LCB')
good('ResponsePlan','R03-04_ready_shape_only_NOT_ACTUAL_M9',ready)
bad('ResponsePlan','R03-04_unsupported_ready',lambda o:o.update(evidence_status='M9_UNSUPPORTED'),base_obj=ready)
bad('OptimizationResult','R03-04_inconclusive_contains_ready',lambda o:o.update(status='INCONCLUSIVE',candidate_plan=ready),False)
confirmed=copy.deepcopy(examples['DetectionRecord']);confirmed.update(confirmation_status='CONFIRMED',confirmation_basis='SUBCATEGORY_DISAMBIGUATION',subcategory_confirmation_evidence=[examples['Evidence']],disambiguation_version='design_disambiguation_fixture')
good('DetectionRecord','R04-03_confirmed_shape',confirmed)
for status in ('UNKNOWN','REJECTED'):
    obj=copy.deepcopy(examples['DetectionRecord']);obj['confirmation_status']=status;good('DetectionRecord','R04-03_'+status,obj)
legacy_context=copy.deepcopy(examples['DetectionRecord']);legacy_context['validation_status']='CONTEXT_CONFIRMED'
good('DetectionRecord','R04-03_legacy_context_not_final',legacy_context)
for label,change in [
    ('R04-01_keyword_confirmed',{'confirmation_basis':'KEYWORD_ONLY'}),
    ('R04-01_cooccurrence_confirmed',{'confirmation_basis':'CO_OCCURRENCE_ONLY'}),
    ('R04-02_no_subtype_evidence',{'subcategory_confirmation_evidence':[]}),
    ('R04-02_no_disambiguation_version',{'disambiguation_version':None}),
]:bad('DetectionRecord',label,lambda o,c=change:o.update(c),base_obj=confirmed)
bad('DetectionRecord','R04-02_missing_required_validator',lambda o:o.update(required_validator_ids=['valid_calendar_date']),False,confirmed)
bad('DetectionRecord','R04-02_validator_unavailable',lambda o:o.update(validation_results=[{**examples['ValidatorResult'],'status':'UNAVAILABLE'}]),base_obj=confirmed)
bad('DetectionRecord','R04-02_format_pass_without_validator',lambda o:o.update(validation_status='VALIDATED_FORMAT',required_validator_ids=['valid_calendar_date']),False)
salary=copy.deepcopy(legacy_context);salary.update(category='C4',subcategory='SALARY',confirmation_basis='KEYWORD_ONLY',confirmation_reason_codes=['SUBCATEGORY_CONTEXT_REQUIRED'])
employment=copy.deepcopy(salary);employment.update(category='C9',subcategory='SALARY_EMPLOYMENT')
good('DetectionRecord','R04-01_salary_financial_candidate',salary);good('DetectionRecord','R04-01_salary_employment_candidate',employment)
good('DetectionRecord','R04-03_independent_C4_confirmation',{**confirmed,'category':'C4','subcategory':'SALARY'})
good('DetectionRecord','R04-03_independent_C9_confirmation',{**confirmed,'category':'C9','subcategory':'SALARY_EMPLOYMENT'})

current_docs=['docs/DECISIONS_AND_RISKS.md','IMPLEMENTATION_PLAN.md','MODULE_INTERFACE_MATRIX.md','docs/ARCHITECTURE.md','DATA_SCHEMA/README.md','DATA_SCHEMA/PYDANTIC_MODELS.md','TEST_PLAN.md','PROJECT_STATUS.md']
for name in current_docs:require(VERSION in (ROOT/name).read_text(encoding='utf-8'),'DOCUMENT_VERSION:'+name)
for name in ['IMPLEMENTATION_PLAN.md','docs/ARCHITECTURE.md','MODULE_INTERFACE_MATRIX.md']:
    text=(ROOT/name).read_text(encoding='utf-8');require('Phase 3' in text and 'Phase 4' in text and 'EVIDENCE_UNAVAILABLE' in text,'PHASE_GATE_DOC:'+name)
decisions=(ROOT/'docs/DECISIONS_AND_RISKS.md').read_text(encoding='utf-8')
require('D-02 / APPROVED' in decisions and 'D-03 / APPROVED' in decisions and 'D-04 / REQUIRED' in decisions,'ADR_NOT_RECORDED')
previous=read(ROOT/'docs/history/design.1/PRE_UPDATE_HASHES.json')['files']
snapshots=list((ROOT/'docs/history/design.1/snapshot').rglob('*'))
for p in snapshots:
    if p.is_file():require(digest(p)==previous[p.relative_to(ROOT/'docs/history/design.1/snapshot').as_posix()],'PREVIOUS_SNAPSHOT_CHANGED')
for name in ('DESIGN_VALIDATION.json','DESIGN_DELIVERY_MANIFEST.json'):
    require(digest(ROOT/'docs/history/design.1'/name)==previous['docs/'+name],'PREVIOUS_REPORT_CHANGED')
active_files=[]
for child in ROOT.iterdir():
    if child.name in ('OLD','sources'):continue
    for p in ([child] if child.is_file() else child.rglob('*')):
        if p.is_file() and not p.is_relative_to(ROOT/'docs/history'):active_files.append(p)
require(not [p for p in active_files if p.suffix=='.py'],'RUNTIME_CODE_CREATED')
for p in active_files:
    if p.suffix!='.md':continue
    for target in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
        if '://' not in target and not target.startswith('#'):
            require((p.parent/target.split('#')[0]).exists(),'BROKEN_DOCUMENT_LINK:'+target)
require('Phase 0' in (ROOT/'PROJECT_STATUS.md').read_text(encoding='utf-8'),'PHASE0_STATUS_MISSING')
schema_path=ROOT/'DATA_SCHEMA/agent_privacy.schema.json';outputs={schema_path:dump(schema)}
for name in entries:outputs[ROOT/'DATA_SCHEMA/examples'/f'{name}.json']=dump(examples[name])
outputs[ROOT/'DATA_SCHEMA/examples/ResponsePlanSyntheticTestOnly.json']=dump(synthetic)
outputs[ROOT/'DATA_SCHEMA/examples/DetectionCandidateUnknown.json']=dump(legacy_context)
for name in entries:Draft202012Validator(schema,format_checker=FormatChecker()).validate(examples[name])
for path,content in outputs.items():
    if WRITE:path.parent.mkdir(parents=True,exist_ok=True);path.write_text(content,encoding='utf-8')
    else:require(path.read_text(encoding='utf-8')==content,'DERIVED_ARTIFACT_DRIFT:'+path.name)
report={'checked_on':'2026-11-17','design_version':VERSION,'scope':'DOCUMENT_CONFIG_INTERFACE_ONLY_NOT_RUNTIME_OR_EXPERIMENTS','python':platform.python_version(),'dependencies':{x:importlib.metadata.version(x) for x in ('pydantic','jsonschema','PyYAML')},'blueprint_sha256':hashlib.sha256(code.encode()).hexdigest(),'schema_sha256':digest(schema_path),'protocol_sha256':digest(ROOT/'docs/DESIGN_GATE_PROTOCOL.md'),'base_model_count':len(classes),'concrete_module_result_count':len(concrete),'schema_definitions':len(schema['$defs']),'positive_model_json_roundtrips':len(positive),'positive_models':positive,'negative_cases':negative,'positive_regression_cases':positive_regression,'source_provenance_negative_cases':source_negative,'failures':[],'not_checked':['Runtime modules','Actual Broker enforcement','Actual subcategory detector','Actual validator execution','Actual M9 runs','Phase 0 G0','Research experiments']}
gates={'design_version':VERSION,'date':'2026-11-17','scope':'G-DOC_ONLY','overall':'PASS','gates':[
    {'id':'G-DOC-01','status':'PASS','source_files_byte_identical':source_count,'source_archives_unchanged':2,'original_test_policy_unchanged':True},
    {'id':'G-DOC-02','status':'PASS','composition_version':pipeline['composition_version'],'cross_files':8,'validator_files':4,'validator_ids':11,'unresolved_validator_ids':sorted(set(referenced)-set(declared)),'source_negative_cases':len(source_negative)},
    {'id':'G-DOC-03','status':'PASS','checked':'M11 status/provenance/draft gates in interfaces only','runtime_enforcer':'NOT_RUN'},
    {'id':'G-DOC-04','status':'PASS','checked':'Candidate/confirmation separation and prohibited direct confirmation in interfaces only','semantic_disambiguation_runtime':'NOT_RUN'},
    {'id':'G-DOC-05','status':'PASS','model_roundtrips':len(positive),'negative_cases':len(negative),'positive_regression_cases':len(positive_regression),'schema_definitions':len(schema['$defs'])},
    {'id':'G-DOC-06','status':'PASS','updated_document_targets':len(current_docs),'migration_history':'docs/history/design.1','old_schema_auto_execution':'FORBIDDEN'},
    {'id':'G-DOC-07','status':'PASS','runtime_implementation_started':False,'module_tests_run':False,'actual_m9_runs':0,'experiments_run':False,'phase0_G0':'NOT_RUN'},
],'runtime_guarantees_verified':False,'next_engineering_phase':'Phase 0','next_phase_started':False}
if WRITE:
    (ROOT/'docs/DESIGN_VALIDATION.json').write_text(dump(report),encoding='utf-8')
    (ROOT/'docs/BASELINE_GATE_RESULTS.json').write_text(dump(gates),encoding='utf-8')
else:
    stored=read(ROOT/'docs/DESIGN_VALIDATION.json');require(stored==report,'DESIGN_REPORT_DRIFT')
    require(read(ROOT/'docs/BASELINE_GATE_RESULTS.json')==gates,'GATE_REPORT_DRIFT')
print(json.dumps({'version':VERSION,'mode':'WRITE_DERIVED_DESIGN_ARTIFACTS' if WRITE else 'READ_ONLY_RECHECK','overall':'PASS','models':len(classes),'typed_results':len(concrete),'positive_roundtrips':len(positive),'negative_cases':len(negative),'positive_regressions':len(positive_regression),'source_provenance_negatives':len(source_negative),'source_files_unchanged':source_count,'runtime_modules_started':False,'actual_m9_runs':0,'experiments_run':False},ensure_ascii=False,indent=2))
```

版本与哈希条件通过只说明配置引用正确；Schema/Pydantic 拒绝负例只说明本地接口约束正确。最终必须由 Phase 0–5 的真实模块、Store provenance、Enforcer、Sandbox、Mock 工作流与实验数据分别验证对应行为。
