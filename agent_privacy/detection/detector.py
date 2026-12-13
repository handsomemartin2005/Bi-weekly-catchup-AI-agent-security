from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from uuid import uuid4

from agent_privacy.detection.validators import ValidatorRegistry
from agent_privacy.runtime.support import versions
from agent_privacy.schemas.models import DetectionRecord,DetectionRegistry,Evidence,Span


def normalized_view(text):
    pieces=[];offsets=[];start=0
    for i in range(1,len(text)+1):
        if i<len(text) and unicodedata.combining(text[i]):continue
        part=unicodedata.normalize('NFKC',text[start:i]).casefold()
        pieces.append(part);offsets.extend([(start,i)]*len(part));start=i
    normalized=unicodedata.normalize('NFKC',text).casefold()
    # Rare composition across non-combining characters keeps a conservative
    # source bounding span rather than inventing exact offsets or quadratic diff.
    if ''.join(pieces)!=normalized:offsets=[(0,len(text))]*len(normalized)
    return normalized,offsets


def phrase_match(text,phrase):
    phrase=unicodedata.normalize('NFKC',phrase).casefold()
    if not phrase:return None
    if phrase.isascii() and any(c.isalpha() for c in phrase):return re.search(r'(?<![a-z0-9])'+re.escape(phrase)+r'(?![a-z0-9])',text)
    return re.search(re.escape(phrase),text)


@dataclass(frozen=True)
class CrossLink:
    rule_id: str
    field_ids: tuple
    same_subject: str='UNKNOWN'
    status: str='CANDIDATE'


class SensitiveDetector:
    def __init__(self,store,snapshot,semantic_config: Path,settings: dict,validators=None):
        self.store=store;self.snapshot=snapshot;self.settings=settings;self.validators=validators or ValidatorRegistry()
        semantic=json.loads(semantic_config.read_text(encoding='utf-8'));self.aliases=semantic['aliases'];self.semantic_version=semantic['version']
        self.pipeline_hash=hashlib.sha256((semantic_config.parent.parent/'dictionary/pipeline_manifest.yaml').read_bytes()).hexdigest()
        self.cross_links=()
        self.last_stages=()

    def detect(self,ctx,fields,*,personal_field_ids=(),semantic_labels=None,region=None):
        personal_ids=set(personal_field_ids);semantic_labels=semantic_labels or {};unresolved=set()
        regex_by_label={(r.category,r.subcategory):r for r in self.snapshot.regex_rules.values()}
        dict_by_label={(r.category,r.subcategory):r for r in self.snapshot.dictionary_rules.values()}
        meta={};candidates=[];stages=[];overflow=[]
        for field in fields.fields:
            value=self.store.value(ctx,field.value_ref);raw=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
            if len(raw)>self.settings['max_text_chars']:
                overflow.append((field,raw));continue
            text,offsets=normalized_view(raw)
            personal=field.field_id in personal_ids or bool(re.search(r'(?i)\b(?:my|mine|me|i|patient|account holder|customer|user)\b|本人|我的|患者|用户|持有人',text))
            negative=not personal and bool(re.search(r'(?i)(?<![@\w])(?:example|sample|placeholder)\s+(?:ssn|phone|email|id|value|number)\b|public hotline|示例|虚构|客服电话',text))
            meta[field.field_id]=(field,raw,text,offsets,personal,negative,set(semantic_labels.get(field.field_id,())))
        stages.append('REGEX')
        for field,raw,text,offsets,personal,negative,trusted in meta.values():
            for label,rule in regex_by_label.items():
                for pattern in rule.patterns:
                    for match in re.finditer(pattern,raw):
                        candidates.append(dict(field=field,label=label,rule=rule,rid=rule.rule_id,method='REGEX',span=(match.start(),match.end()),candidate=match.group(0)))
        stages.append('DICTIONARY')
        present={(c['field'].field_id,c['label']) for c in candidates}
        for field,raw,text,offsets,personal,negative,trusted in meta.values():
            for label,rule in regex_by_label.items():
                if (field.field_id,label) in present:continue
                category,sub=label
                broad=next((m for term in dict_by_label[label].terms if (m:=phrase_match(text,term))),None)
                unique=next((m for term in self.aliases[sub] if (m:=phrase_match(text,term))),None)
                direct=f'{category}.{sub}' in trusted
                derived=sub=='INCOME' and any(phrase_match(text,t) for t in self.aliases['SALARY'])
                if broad or unique or direct or derived:
                    match=unique or broad
                    span=None if direct or match is None else (offsets[match.start()][0],offsets[match.end()-1][1])
                    candidates.append(dict(field=field,label=label,rule=rule,rid=dict_by_label[label].dictionary_id if broad else f'SEMANTIC_{sub}_V1',method='DICTIONARY' if broad and not unique else 'CONTEXT',span=span,candidate=raw))
        stages.append('CONTEXT')
        for c in candidates:
            field,raw,text,offsets,personal,negative,trusted=meta[c['field'].field_id];category,sub=c['label']
            unique=any(phrase_match(text,t) for t in self.aliases[sub]);direct=f'{category}.{sub}' in trusted
            derived=sub=='INCOME' and any(phrase_match(text,t) for t in self.aliases['SALARY'])
            strong=sub in ('CN_ID_CARD','US_SSN','BANK_CARD','EMAIL','CN_MOBILE','US_PHONE','INTERNATIONAL_PHONE','IP_ADDRESS') and c['method']=='REGEX'
            subtype=bool(unique or direct or derived or strong)
            if sub=='WORK_EMAIL':subtype=bool(direct or unique)
            if sub in ('DATE','TIME','DATETIME'):subtype=direct or bool(unique and personal and re.search('birth|appointment|日程|生日|预约',text))
            if sub=='HEALTH_BEHAVIOR' and phrase_match(text,'clinic'):subtype=bool(re.search(r'visit|attend|就诊|看病',text))
            if sub=='SALARY_EMPLOYMENT':subtype=direct or bool(unique and personal and re.search(r'\d|paid|薪资|工资',text))
            c.update(raw=raw,personal=personal,negative=negative,subtype=subtype,basis='EXPLICIT_IDENTIFIER_SUBTYPE' if strong else 'SUBCATEGORY_DISAMBIGUATION' if subtype else 'KEYWORD_ONLY')
        stages.append('VALIDATION')
        for c in candidates:
            required=list(c['rule'].validation.validators)
            if c['label'][1]=='ICD_CODES':required=sorted(set(required)|{'icd_version_lookup'})
            checks=[self.validators.check(v,c['candidate']) for v in required]
            unresolved.update(v.validator_id for v in checks if v.status=='UNAVAILABLE')
            c.update(required=required,checks=checks,confirmed=bool(c['personal'] and c['subtype'] and all(v.status=='PASS' for v in checks) and not c['negative']))
        stages.append('CROSS_CATEGORY_LINKAGE')
        labels={}
        for c in candidates:labels.setdefault(c['label'][0],set()).add(c['field'].field_id)
        links=[]
        for rule in self.snapshot.cross_rules.values():
            ids=set().union(*(labels.get(category,set()) for category in rule.categories))
            if sum(bool(labels.get(category)) for category in rule.categories)>=2:
                links.append(CrossLink(rule.rule_id,tuple(sorted(ids,key=str))))
        self.cross_links=tuple(links)
        stages.append('MULTI_LABEL_MERGE')
        merged={}
        for c in candidates:
            category,sub=c['label'];d=self._record(ctx,c['field'],category,sub,c['rid'],c['method'],c['span'],c['checks'],c['confirmed'],c['negative'],c['personal'],c['basis'],c['required'],[],c['raw'],c['candidate'])
            merged[(d.field_id,d.category,d.subcategory,d.rule_id,d.span_start,d.span_end)]=d
        for link in links:
            if not link.field_ids:continue
            field,raw,*_=meta[link.field_ids[0]]
            d=self._record(ctx,field,'UNKNOWN','CROSS_CATEGORY_LINKAGE',link.rule_id,'CROSS_FIELD',None,[],False,False,False,
                'CO_OCCURRENCE_ONLY',[],list(link.field_ids[1:]),raw,None)
            merged[(d.field_id,'CROSS_FIELD',link.rule_id)]=d
        for field,raw in overflow:
            d=self._record(ctx,field,'UNKNOWN','UNKNOWN','M1_SCAN_LIMIT','CONTEXT',None,[],False,False,False,'INSUFFICIENT_EVIDENCE',[],[],raw,None);merged[(d.field_id,'UNKNOWN')]=d
        self.last_stages=tuple(stages)
        return DetectionRegistry(**versions(),response_id=fields.response_id,pipeline_version=self.snapshot.pipeline.composition_version,
            pipeline_manifest_hash=self.pipeline_hash,detections=list(merged.values()),unresolved_validator_ids=sorted(unresolved),
            reason_codes=['SIX_STAGE_PIPELINE','SUBCATEGORY_CONFIRMATION_SEPARATE','LINKAGE_NOT_IDENTITY'])

    def _record(self,ctx,field,category,sub,rid,method,span,checks,confirmed,rejected,personal,basis,required,related,raw,candidate):
        source_ref=field.value_ref
        if field.data_type!='STRING':
            source_ref=self.store.put_json(ctx,'NORMALIZED',{'text':raw,'parent_value_ref':field.value_ref,'field_id':str(field.field_id),'rule_version':'SCALAR_TEXT_V1'},readers=[self.store.services.enforcer,self.store.services.sandbox])
        evidence_ref=self.store.put_json(ctx,'PRIVATE',{'field_id':str(field.field_id),'rule_id':rid,'semantic_rule_version':self.semantic_version,
            'personal_linkage':personal,'subtype_basis':basis,'span':span,'source_text_ref':source_ref,'related_field_ids':list(map(str,related)),
            'same_subject':'UNKNOWN','validator_results':[c.model_dump(mode='json') for c in checks]},readers=[self.store.services.necessity,self.store.services.enforcer,self.store.services.sandbox,self.store.services.optimizer])
        confidence=float(self.settings['confirmed_confidence'] if confirmed else self.settings['candidate_confidence'])
        evidence=Evidence(evidence_id=uuid4(),kind='SUBCATEGORY_DISAMBIGUATION' if confirmed else 'CANDIDATE_MATCH',source_ref=evidence_ref,
            field_ids=[field.field_id],span=Span(start=span[0],end=span[1]) if span else None,confidence=confidence)
        validation='REJECTED' if rejected else 'VALIDATED_FORMAT' if checks and all(c.status=='PASS' for c in checks) else 'CONTEXT_CONFIRMED' if confirmed else 'UNKNOWN' if any(c.status=='UNAVAILABLE' for c in checks) else 'CANDIDATE'
        return DetectionRecord(detection_id=uuid4(),field_id=field.field_id,rule_id=rid,category=category,subcategory=sub,detection_method=method,
            validation_status=validation,span_start=span[0] if span else None,span_end=span[1] if span else None,source_text_ref=source_ref,
            confidence=confidence,evidence=[evidence],related_field_ids=related,validation_results=checks,candidate_status='CANDIDATE',
            confirmation_status='REJECTED' if rejected else 'CONFIRMED' if confirmed else 'UNKNOWN',confirmation_basis=basis,
            subcategory_confirmation_evidence=[evidence] if confirmed else [],disambiguation_version=self.semantic_version,
            required_validator_ids=required,confirmation_reason_codes=['SUBTYPE_PERSONAL_CONTEXT' if confirmed else 'NEGATIVE_CONTEXT' if rejected else 'INSUFFICIENT_SUBTYPE_EVIDENCE'])
