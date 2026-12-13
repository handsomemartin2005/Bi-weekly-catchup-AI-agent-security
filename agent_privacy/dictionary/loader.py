"""Read-only, pinned M1/source bundle loading. Does not execute any detection stage."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
import hashlib
from pathlib import Path, PurePosixPath
import re
from types import MappingProxyType

from agent_privacy.common.errors import ErrorCode, PrivacyError
from agent_privacy.dictionary.parsing import canonical_json, parse_structured
from agent_privacy.dictionary.resolution import ValidatorReadiness, validator_readiness
from agent_privacy.dictionary.source_models import (
    BuildSummary, ContextRule, CrossRule, DictionaryRule, PolicyTests, RegexRule,
    SourceLock, SourceManifest, SourcePolicy, ValidationConfig, ValidatorDocument,
)
from agent_privacy.schemas.models import PipelineManifest
from agent_privacy.schemas.validation import validate_contract_json

M1_ROOT = 'sources/agent_privacy_m1_dictionary_v1/dictionary'
TAXONOMY = (
    ('C1','identity','Identity'), ('C2','contact','Contact'),
    ('C3','location','Location'), ('C4','financial','Financial'),
    ('C5','medical','Medical'), ('C6','temporal','Temporal'),
    ('C7','social_relations','Social Relations'), ('C8','behavioral','Behavioral'),
    ('C9','employment','Employment'),
)


def _require(condition: bool, code: ErrorCode = ErrorCode.RULE_INVALID) -> None:
    if not condition:
        raise PrivacyError(code)


def _project_path(root: Path, relative: str, *, prefix: str | None = None) -> Path:
    pure = PurePosixPath(relative)
    _require(bool(relative) and not pure.is_absolute() and '..' not in pure.parts
             and '\\' not in relative and ':' not in relative, ErrorCode.SOURCE_PATH_INVALID)
    path = root.joinpath(*pure.parts)
    resolved = path.resolve()
    _require(resolved.is_relative_to(root), ErrorCode.SOURCE_PATH_INVALID)
    if prefix:
        _require(pure.parts[:len(PurePosixPath(prefix).parts)] == PurePosixPath(prefix).parts, ErrorCode.SOURCE_PATH_INVALID)
        _require(resolved.is_relative_to(root/prefix), ErrorCode.SOURCE_PATH_INVALID)
    _require(not any(p.is_symlink() for p in (path, *path.parents) if p != root and p.is_relative_to(root)), ErrorCode.SOURCE_PATH_INVALID)
    return path


def _read(path: Path, *, limit: int) -> bytes:
    try:
        _require(path.is_file(), ErrorCode.SOURCE_FILE_MISSING)
        _require(path.stat().st_size <= limit, ErrorCode.PARSER_LIMIT_EXCEEDED)
        with path.open('rb') as handle:
            data = handle.read(limit + 1)
        _require(len(data) <= limit, ErrorCode.PARSER_LIMIT_EXCEEDED)
        return data
    except PrivacyError:
        raise
    except OSError:
        raise PrivacyError(ErrorCode.SOURCE_FILE_MISSING) from None


def load_config(root: Path) -> ValidationConfig:
    # The fixed, trusted bootstrap config is not a tool response or public input.
    try:
        path = _project_path(root, 'configs/static_validation.json')
        return validate_contract_json(ValidationConfig, path.read_bytes())
    except OSError:
        raise PrivacyError(ErrorCode.SOURCE_FILE_MISSING) from None


@dataclass(frozen=True)
class DictionarySnapshot:
    manifest: SourceManifest
    policy: SourcePolicy
    regex_rules: Mapping[str, RegexRule]
    dictionary_rules: Mapping[str, DictionaryRule]
    context_rules: Mapping[str, ContextRule]
    cross_rules: Mapping[str, CrossRule]
    validators: Mapping[str, ValidatorReadiness]
    policy_tests: PolicyTests = field(repr=False)
    source_files_verified: int
    source_bytes_verified: int
    yaml_files_parsed: int
    pattern_count: int
    _pipeline: PipelineManifest = field(repr=False)

    @property
    def pipeline(self) -> PipelineManifest:
        return self._pipeline.model_copy(deep=True)

    def report(self) -> dict:
        unresolved = sorted(k for k,v in self.validators.items() if not v.definition_available)
        return {
            'schema_version':self._pipeline.schema_version,
            'rule_version':self.manifest.version,
            'composition_version':self._pipeline.composition_version,
            'status':'PASS_WITH_LIMITATIONS' if self.validators else 'PASS',
            'scope':'PHASE0_STATIC_SOURCE_VALIDATION',
            'source_files_verified':self.source_files_verified,
            'source_bytes_verified':self.source_bytes_verified,
            'yaml_files_parsed':self.yaml_files_parsed,
            'categories':len(self.manifest.categories),
            'subcategories':sum(len(c.subcategories) for c in self.manifest.categories),
            'regex_files':len(self.regex_rules), 'dictionary_files':len(self.dictionary_rules),
            'context_files':len(self.context_rules), 'regex_patterns_compiled':self.pattern_count,
            'cross_category_files':len(self.cross_rules),
            'validator_definition_files':len(self._pipeline.validator_files),
            'registered_validator_ids':len(self.validators),
            'unresolved_definition_ids':unresolved,
            'unavailable_implementation_ids':sorted(self.validators),
            'missing_validator_behavior':{'result':'UNAVAILABLE','validation_status':'UNKNOWN','candidate_status':'CANDIDATE','may_pass':False},
            'policy_cases_present':len(self.policy_tests.cases),
            'policy_cases_executed':0, 'detection_pipeline_executed':False,
            'runtime_release_available':False, 'experiments_run':False,
        }


def load_dictionary(project_root: Path) -> DictionarySnapshot:
    root = project_root.resolve()
    config = load_config(root)
    limits = config.parser_limits
    lock_path = _project_path(root,'configs/source_lock.json')
    lock = validate_contract_json(SourceLock, canonical_json(parse_structured(_read(lock_path,limit=limits.max_file_bytes), limits)))
    locked = [f for a in lock.archives for f in a.files]
    _require(len({f.path for f in locked})==len(locked), ErrorCode.SOURCE_LOCK_INVALID)
    _require(len({a.archive_name for a in lock.archives})==len(lock.archives), ErrorCode.SOURCE_LOCK_INVALID)
    raw = {}; total = 0
    for item in locked:
        path = _project_path(root,item.path,prefix='sources')
        payload = _read(path,limit=limits.max_file_bytes)
        total += len(payload)
        _require(total <= limits.max_total_bytes, ErrorCode.PARSER_LIMIT_EXCEEDED)
        _require(len(payload)==item.bytes and hashlib.sha256(payload).hexdigest()==item.sha256, ErrorCode.INTEGRITY_MISMATCH)
        try:
            payload.decode('utf-8')
        except UnicodeError:
            raise PrivacyError(ErrorCode.STRUCTURED_DATA_INVALID) from None
        raw[item.path] = payload
    actual = set()
    for path in (root/'sources').rglob('*'):
        _require(path.resolve().is_relative_to(root/'sources'),ErrorCode.SOURCE_PATH_INVALID)
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
    _require(actual==set(raw),ErrorCode.SOURCE_LOCK_INVALID)
    pipeline_path = _project_path(root,'dictionary/pipeline_manifest.yaml')
    pipeline = validate_contract_json(PipelineManifest,canonical_json(parse_structured(_read(pipeline_path,limit=limits.max_file_bytes),limits)))
    _require(pipeline.schema_version==config.schema_version and pipeline.composition_version==config.composition_version,ErrorCode.VERSION_INCOMPATIBLE)
    base = (root/M1_ROOT)
    _require((pipeline_path.parent/pipeline.source_root).resolve()==base,ErrorCode.SOURCE_PATH_INVALID)
    archive = next((a for a in lock.archives if a.archive_name=='agent_privacy_m1_dictionary_v1.zip'),None)
    _require(archive is not None and pipeline.source_archive_sha256==archive.archive_sha256,ErrorCode.INTEGRITY_MISMATCH)

    def data(relative: str) -> bytes:
        _project_path(root,M1_ROOT+'/'+relative,prefix=M1_ROOT)
        key = M1_ROOT+'/'+relative
        _require(key in raw,ErrorCode.SOURCE_FILE_MISSING)
        return raw[key]

    yaml_seen = set()
    def parse(model, relative):
        result = validate_contract_json(model,canonical_json(parse_structured(data(relative),limits)))
        if relative.endswith('.yaml'):
            yaml_seen.add(relative)
        return result

    manifest = parse(SourceManifest,'manifest.yaml')
    policy = parse(SourcePolicy,'DETECTION_POLICY.yaml')
    _require(manifest.version==config.rule_version,ErrorCode.VERSION_INCOMPATIBLE)
    _require(tuple((c.category_id,c.slug,c.name_en) for c in manifest.categories)==TAXONOMY)

    def registration(reg):
        payload = data(reg.path)
        _require(hashlib.sha256(payload).hexdigest()==reg.sha256,ErrorCode.INTEGRITY_MISMATCH)
        own = parse_structured(payload,limits).get('version')
        _require(reg.declared_file_version==own and reg.artifact_version==(own or manifest.version),ErrorCode.VERSION_INCOMPATIBLE)
        _require(reg.version_source==('FILE' if own else 'M1_MANIFEST'),ErrorCode.VERSION_INCOMPATIBLE)

    _require(pipeline.source_manifest.path=='manifest.yaml' and pipeline.original_policy.path=='DETECTION_POLICY.yaml')
    registration(pipeline.source_manifest);registration(pipeline.original_policy)
    regex_rules = {}; dictionaries = {}; contexts = {}; rule_ids = set(); sub_ids = set(); references = defaultdict(list); pattern_count = 0

    def unique_rule(rule):
        rid = rule.rule_id if hasattr(rule,'rule_id') else rule.dictionary_id
        _require(rid not in rule_ids);rule_ids.add(rid)

    for category in manifest.categories:
        for sub in category.subcategories:
            _require((category.category_id,sub.subcategory_id) not in sub_ids)
            sub_ids.add((category.category_id,sub.subcategory_id))
            for kind,family,model,target in (
                ('regex','regex_patterns',RegexRule,regex_rules),
                ('dictionary','dictionaries',DictionaryRule,dictionaries),
                ('context','context_rules',ContextRule,contexts),
            ):
                relative = getattr(sub.files,kind)
                _require(relative==f'{family}/{category.slug}/{sub.slug}.yaml')
                rule = parse(model,relative)
                _require(rule.category==category.category_id and rule.subcategory==sub.subcategory_id)
                _require(relative not in target)
                unique_rule(rule);target[relative]=rule
                if isinstance(rule,RegexRule):
                    for pattern in rule.patterns:
                        try:
                            re.compile(pattern)
                        except (re.error,RecursionError):
                            raise PrivacyError(ErrorCode.RULE_INVALID) from None
                        pattern_count += 1
                    for vid in rule.validation.validators:
                        references[vid].append(relative)

    cross = {}
    for reg in pipeline.cross_category_rules:
        registration(reg);rule=parse(CrossRule,reg.path)
        _require(rule.rule_id==reg.rule_id and rule.categories==tuple(reg.categories))
        unique_rule(rule);cross[reg.path]=rule
    declared = {}; definitions = {}
    for reg in pipeline.validator_files:
        registration(reg);document=parse(ValidatorDocument,reg.path)
        _require(tuple(reg.validator_ids)==tuple(v.id for v in document.validators))
        for definition in document.validators:
            _require(definition.id not in declared)
            declared[definition.id]=reg;definitions[definition.id]=definition
    _require({v.validator_id for v in pipeline.validators}==set(declared)|set(references))
    readiness = {}
    for reg in pipeline.validators:
        _require(sorted(reg.referenced_by)==sorted(references[reg.validator_id]))
        _require(reg.implementation_version is None and reg.implementation_sha256 is None,ErrorCode.VALIDATOR_UNRESOLVED)
        if reg.validator_id in declared:
            source = declared[reg.validator_id]
            _require(reg.status=='DECLARED_NOT_IMPLEMENTED' and reg.definition_file==source.path)
            _require(reg.definition_sha256==source.sha256 and reg.definition_version==source.artifact_version,ErrorCode.INTEGRITY_MISMATCH)
        else:
            _require(reg.status=='UNRESOLVED' and reg.definition_file is None and reg.definition_sha256 is None and reg.definition_version is None)
        readiness[reg.validator_id]=validator_readiness(reg)
    _require(policy.pipeline==('REGEX_CANDIDATE','DICTIONARY_CANDIDATE','CONTEXT_DISAMBIGUATION','VALIDATION','MULTI_LABEL_MERGE'))
    tests = parse(PolicyTests,'tests/test_policy.yaml')
    known_labels = {c+'.'+s for c,s in sub_ids}
    _require(len({t.id for t in tests.cases})==len(tests.cases))
    _require(all(label in known_labels for case in tests.cases for label in case.expected))
    summary = validate_contract_json(BuildSummary,canonical_json(parse_structured(raw['sources/agent_privacy_m1_dictionary_v1/BUILD_SUMMARY.json'],limits)))
    _require(summary.categories==len(manifest.categories) and summary.subcategories==len(sub_ids))
    _require((summary.regex_files,summary.dictionary_files,summary.context_files,summary.cross_category_files,summary.validator_files)==(len(regex_rules),len(dictionaries),len(contexts),len(cross),len(pipeline.validator_files)))
    expected_yaml = {p.removeprefix(M1_ROOT+'/') for p in raw if p.startswith(M1_ROOT+'/') and p.endswith('.yaml')}
    _require(yaml_seen==expected_yaml)
    _require(summary.total_files==sum(p.startswith(M1_ROOT+'/') for p in raw))
    return DictionarySnapshot(
        manifest=manifest,policy=policy,regex_rules=MappingProxyType(regex_rules),
        dictionary_rules=MappingProxyType(dictionaries),context_rules=MappingProxyType(contexts),
        cross_rules=MappingProxyType(cross),validators=MappingProxyType(readiness),policy_tests=tests,
        source_files_verified=len(raw),source_bytes_verified=total,yaml_files_parsed=len(yaml_seen),
        pattern_count=pattern_count,_pipeline=pipeline,
    )
