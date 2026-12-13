from __future__ import annotations

from datetime import date, datetime
import hashlib
import ipaddress
from pathlib import Path
import re,json

from agent_privacy.schemas.models import ValidatorResult
from agent_privacy.common.errors import ErrorCode,PrivacyError


class ValidatorRegistry:
    """Allowlisted deterministic checks. No account/identity existence queries.

    The three helpers absent from the original delivery are explicit runtime
    implementations, not edits to M1. ICD needs a separately licensed/versioned
    terminology resource; absent data produces UNAVAILABLE, never PASS.
    """
    VERSION='validators-0.1.0'
    IBAN_LENGTHS={'GB':22,'DE':22,'FR':27,'ES':24,'IT':27,'NL':18,'BE':16,'CH':21,'AT':20,'IE':22,'PL':28,'PT':25,'SE':24,'NO':15,'DK':18,'FI':18,'LU':20,'GR':27,'CZ':24,'RO':24,'SA':24,'AE':23}
    def __init__(self,*,icd_codes=None,icd_version=None):
        self.icd_codes=frozenset(icd_codes or ());self.icd_version=icd_version
        self.handlers={
            'valid_calendar_date':self.cn_date,'calendar_date_parse':self.calendar_date,
            'cn_id_card_checksum':self.cn_id,'ssn_invalid_group_checks':self.ssn,
            'luhn_optional_candidate_check':self.luhn,'aba_routing_checksum':self.aba,
            'iban_country_length':self.iban_length,'iban_mod97':self.iban_mod97,
            'ipaddress_parse_and_range_check':self.ip,'latitude_longitude_range':self.coordinates,
            'icd_version_lookup':self.icd,
        }

    @property
    def implementation_hash(self):return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

    def validate_manifest(self,path,snapshot):
        """Resolve the static source registration with a separate runtime overlay.

        The file does not select Python callables: only the fixed handlers above
        can execute. Missing terminology remains unavailable despite code presence.
        """
        try:
            manifest=json.loads(Path(path).read_text(encoding='utf-8'))
            if manifest['registry_version']!=self.VERSION or manifest['implementation_sha256']!=self.implementation_hash:raise ValueError()
            entries=manifest['validators'];by_id={r['validator_id']:r for r in entries}
            if len(by_id)!=len(entries) or set(by_id)!=set(self.handlers):raise ValueError()
            for source in snapshot.pipeline.validators:
                item=by_id[source.validator_id]
                if any(item[k]!=getattr(source,k) for k in ('definition_file','definition_sha256','definition_version')):raise ValueError()
                expected='RESOURCE_UNAVAILABLE' if source.validator_id=='icd_version_lookup' else 'IMPLEMENTED'
                if item['availability']!=expected or item['implementation_version']!=self.VERSION:raise ValueError()
            return manifest
        except (ValueError,KeyError,TypeError,OSError):raise PrivacyError(ErrorCode.VALIDATOR_UNRESOLVED) from None

    def check(self,validator_id,value):
        handler=self.handlers.get(validator_id)
        if handler is None:return ValidatorResult(validator_id=validator_id,implementation_version=None,status='UNAVAILABLE',reason_codes=['VALIDATOR_UNRESOLVED'])
        try:status=handler(str(value))
        except (ValueError,TypeError,IndexError,OverflowError):status='FAIL'
        return ValidatorResult(validator_id=validator_id,implementation_version=self.VERSION,status=status,
            reason_codes=['DETERMINISTIC_FORMAT_ONLY'] if status=='PASS' else ['RESOURCE_UNAVAILABLE' if status=='UNAVAILABLE' else 'FORMAT_NOT_CONFIRMED'])

    @staticmethod
    def cn_date(value):
        digits=re.sub(r'\s','',value)
        if len(digits)==18:date(int(digits[6:10]),int(digits[10:12]),int(digits[12:14]));return 'PASS'
        return 'NOT_APPLICABLE'

    @staticmethod
    def calendar_date(value):
        value=value.strip().replace('年','-').replace('月','-').replace('日','').replace('/','-')
        parts=value.split('-')
        if len(parts)!=3:return 'NOT_APPLICABLE'
        if len(parts[0])!=4:return 'UNAVAILABLE'  # No guessed day/month or century.
        date(*map(int,parts));return 'PASS'

    @staticmethod
    def cn_id(value):
        value=value.strip().upper()
        if not re.fullmatch(r'\d{17}[\dX]',value):return 'FAIL'
        ValidatorRegistry.cn_date(value)
        weights=(7,9,10,5,8,4,2,1,6,3,7,9,10,5,8,4,2)
        return 'PASS' if '10X98765432'[sum(int(n)*w for n,w in zip(value[:17],weights))%11]==value[-1] else 'FAIL'

    @staticmethod
    def ssn(value):
        value=re.sub(r'[- ]','',value)
        if not re.fullmatch(r'\d{9}',value):return 'FAIL'
        return 'PASS' if value[:3] not in ('000','666') and int(value[:3])<900 and value[3:5]!='00' and value[5:]!='0000' else 'FAIL'

    @staticmethod
    def luhn(value):
        value=re.sub(r'[ -]','',value)
        if not value.isdigit() or not 13<=len(value)<=19 or len(set(value))==1:return 'FAIL'
        total=0
        for i,n in enumerate(reversed(value)):
            number=int(n)*(2 if i%2 else 1);total+=number-9 if number>9 else number
        return 'PASS' if total%10==0 else 'FAIL'

    @staticmethod
    def aba(value):
        if not re.fullmatch(r'\d{9}',value) or len(set(value))==1:return 'FAIL'
        n=list(map(int,value));return 'PASS' if (3*(n[0]+n[3]+n[6])+7*(n[1]+n[4]+n[7])+n[2]+n[5]+n[8])%10==0 else 'FAIL'

    @classmethod
    def iban_length(cls,value):
        value=re.sub(r'\s','',value).upper();length=cls.IBAN_LENGTHS.get(value[:2])
        if length is None:return 'UNAVAILABLE'
        return 'PASS' if len(value)==length and re.fullmatch(r'[A-Z]{2}\d{2}[A-Z0-9]+',value) else 'FAIL'

    @staticmethod
    def iban_mod97(value):
        value=re.sub(r'\s','',value).upper()
        if not re.fullmatch(r'[A-Z]{2}\d{2}[A-Z0-9]+',value):return 'FAIL'
        rem=0
        for c in value[4:]+value[:4]:
            for digit in (c if c.isdigit() else str(ord(c)-55)):rem=(rem*10+int(digit))%97
        return 'PASS' if rem==1 else 'FAIL'

    @staticmethod
    def ip(value):ipaddress.ip_address(value.strip());return 'PASS'

    @staticmethod
    def coordinates(value):
        nums=re.findall(r'[+-]?\d+(?:\.\d+)?',value)
        return 'PASS' if len(nums)==2 and -90<=float(nums[0])<=90 and -180<=float(nums[1])<=180 else 'FAIL'

    def icd(self,value):
        if not self.icd_version or not self.icd_codes:return 'UNAVAILABLE'
        return 'PASS' if value.upper() in self.icd_codes else 'FAIL'
