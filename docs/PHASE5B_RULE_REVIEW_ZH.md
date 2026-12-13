# Phase 5B 规则与图谱核对表

2026-11-19。来源词典 1.0.0，中文与英文。勾选框供人工审阅。每个子类列出完整正则、原词项、工程消歧别名、验证器和上下文来源。

## 待裁定的实验口径

- [ ] region 标记如何参与运行时过滤，中美号码与国际号码重叠如何标注。
- [ ] 源上下文 YAML 与实际确认条件逐项比对，检查个人归属、负例和多标签。
- [ ] ICD 版本表与 IBAN 地区覆盖。
- [ ] 图谱边和字段匹配分别标注，记录审阅者、裁决者及分歧。
- [ ] 确定工具别名来源、类型冲突、未匹配，以及留出工具或 Schema 家族的评估口径。
- [ ] 核对真实模型多步调用、M9 前缀重采样、轨迹重放和本轮回归记录。
- [ ] 在 calibration 确定阈值、成本权重、重复数、调用预算、停止规则和统计方案。

## 图谱快照

A/B 共用完整图谱，514 个节点、2,381 条边。C/D 共用结构图谱，111 个节点、99 条边。图谱构建器支持工具别名，当前完整快照的 ALIAS_OF 边数为 0。三组实际声明的字段组合为金额和币种、时间和时区、经度和纬度。

| 关系 | 完整图谱 | 结构图谱 |
|---|---:|---:|
| `ALIAS_OF` | 0 | 0 |
| `CAN_BE_REPRESENTED_AS` | 870 | 0 |
| `CONSTRAINED_BY` | 29 | 0 |
| `DERIVED_FROM` | 9 | 0 |
| `HAS_INPUT_FIELD` | 20 | 20 |
| `HAS_OUTPUT_FIELD` | 67 | 67 |
| `INSTANCE_OF` | 186 | 12 |
| `MUST_CO_OCCUR_WITH` | 6 | 0 |
| `PARENT_OF` | 101 | 0 |
| `SENSITIVE_AS` | 1073 | 0 |
| `USED_BY_ACTION` | 20 | 0 |

## 运行时验证器

| ID | 状态 | 外部资源 |
|---|---|---|
| `aba_routing_checksum` | IMPLEMENTED | — |
| `calendar_date_parse` | IMPLEMENTED | — |
| `cn_id_card_checksum` | IMPLEMENTED | — |
| `iban_country_length` | IMPLEMENTED | — |
| `iban_mod97` | IMPLEMENTED | — |
| `icd_version_lookup` | RESOURCE_UNAVAILABLE | LICENSED_VERSIONED_ICD_TABLE |
| `ipaddress_parse_and_range_check` | IMPLEMENTED | — |
| `latitude_longitude_range` | IMPLEMENTED | — |
| `luhn_optional_candidate_check` | IMPLEMENTED | — |
| `ssn_invalid_group_checks` | IMPLEMENTED | — |
| `valid_calendar_date` | IMPLEMENTED | — |

## 跨类别候选关系

- `CROSS_BEHAVIORAL_TEMPORAL_001` · C8, C6 · `cross_category/behavioral_temporal.yaml`
- `CROSS_FINANCIAL_EMPLOYMENT_001` · C4, C9 · `cross_category/financial_employment.yaml`
- `CROSS_IDENTITY_CONTACT_001` · C1, C2 · `cross_category/identity_contact.yaml`
- `CROSS_IDENTITY_LOCATION_001` · C1, C3 · `cross_category/identity_location.yaml`
- `CROSS_MEDICAL_LOCATION_001` · C5, C3 · `cross_category/medical_location.yaml`
- `CROSS_MEDICAL_TEMPORAL_001` · C5, C6 · `cross_category/medical_temporal.yaml`
- `CROSS_MULTI_ATTRIBUTE_LINKAGE_001` · C1, C2, C3, C4, C5, C6, C7, C8, C9 · `cross_category/multi_attribute_linkage.yaml`
- `CROSS_SOCIAL_IDENTITY_001` · C7, C1 · `cross_category/social_identity.yaml`


## C1 身份标识

### CN_ID_CARD · 中国居民身份证号码

- [ ] 已核对
- 地区 `CN`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　居民身份证、身份证号码、chinese national id
- 源正则验证器　cn_id_card_checksum、valid_calendar_date
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/cn_id_card.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/cn_id_card.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/cn_id_card.yaml)

```regex
(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[0-9Xx](?![0-9Xx])
```

### CN_PASSPORT · 中国护照号码

- [ ] 已核对
- 地区 `CN`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　中国护照、chinese passport
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/cn_passport.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/cn_passport.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/cn_passport.yaml)

```regex
(?<![A-Z0-9])(?:[EG]\d{8}|[A-Z]\d{7,8})(?![A-Z0-9])
```

### CN_RESIDENT_PERMIT · 中国居住证编号

- [ ] 已核对
- 地区 `CN`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　居住证、resident permit
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/cn_resident_permit.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/cn_resident_permit.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/cn_resident_permit.yaml)

```regex
(?<!\d)\d{15,18}(?!\d)
```

### CN_DRIVER_LICENSE · 中国驾驶证编号

- [ ] 已核对
- 地区 `CN`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　中国驾驶证、驾驶证、chinese driving license
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/cn_driver_license.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/cn_driver_license.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/cn_driver_license.yaml)

```regex
(?<!\d)\d{12}(?!\d)
```

### US_SSN · 美国社会安全号码

- [ ] 已核对
- 地区 `US`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　ssn、social security number、社会安全号码
- 源正则验证器　ssn_invalid_group_checks
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/us_ssn.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/us_ssn.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/us_ssn.yaml)

```regex
(?<!\d)(?!000|666|9\d\d)\d{3}[- ]?(?!00)\d{2}[- ]?(?!0000)\d{4}(?!\d)
```

### US_PASSPORT · 美国护照号码

- [ ] 已核对
- 地区 `US`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　us passport、美国护照
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/us_passport.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/us_passport.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/us_passport.yaml)

```regex
(?<![A-Z0-9])(?:\d{9}|[A-Z]\d{8})(?![A-Z0-9])
```

### US_DRIVER_LICENSE · 美国驾照编号

- [ ] 已核对
- 地区 `US`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　身份证、护照、驾驶证、居住证、社会安全号码、SSN、passport、driver license、national ID、identity number
- 运行时消歧别名　us driver license、美国驾照
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/us_driver_license.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/us_driver_license.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/us_driver_license.yaml)

源正则列表为空。

### NATIONAL_ID · 其他国家或地区身份证件编号

- [ ] 已核对
- 地区 `INTL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　身份证、护照、驾驶证、居住证、社会安全号码、SSN、passport、driver license、national ID、identity number
- 运行时消歧别名　national id、national identity number
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/national_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/national_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/national_id.yaml)

源正则列表为空。

### GENERIC_PERSONAL_ID · 通用个人身份编号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　身份证、护照、驾驶证、居住证、社会安全号码、SSN、passport、driver license、national ID、identity number
- 运行时消歧别名　personal identifier、个人编号、证件号
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/identity/generic_personal_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/identity/generic_personal_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/identity/generic_personal_id.yaml)

```regex
(?i)\b(?:id|identifier|identification|证件号|身份编号)\s*[:：#-]?\s*[A-Z0-9-]{5,}\b
```


## C2 联系方式

### CN_MOBILE · 中国大陆手机号码

- [ ] 已核对
- 地区 `CN`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　手机号码、手机号、mobile number
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/cn_mobile.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/cn_mobile.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/cn_mobile.yaml)

```regex
(?<!\d)1[3-9]\d{9}(?!\d)
```

### CN_LANDLINE · 中国大陆固定电话号码

- [ ] 已核对
- 地区 `CN`，来源主方法 `format`，默认敏感级别 `medium`。
- 源词项　空
- 运行时消歧别名　固定电话、landline
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/cn_landline.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/cn_landline.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/cn_landline.yaml)

```regex
(?<!\d)(?:0\d{2,3}[- ]?)?\d{7,8}(?!\d)
```

### US_PHONE · 美国电话号码

- [ ] 已核对
- 地区 `US`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　phone number、电话、telephone
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/us_phone.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/us_phone.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/us_phone.yaml)

```regex
(?<!\d)(?:\+?1[- .]?)?(?:\([2-9]\d{2}\)|[2-9]\d{2})[- .]?[2-9]\d{2}[- .]?\d{4}(?!\d)
```

### INTERNATIONAL_PHONE · 国际电话号码

- [ ] 已核对
- 地区 `INTL`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　international phone、国际电话
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/international_phone.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/international_phone.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/international_phone.yaml)

```regex
(?<!\w)\+[1-9]\d{7,14}(?!\d)
```

### EMAIL · 电子邮箱地址

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　email、电子邮箱、电子邮件
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/email.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/email.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/email.yaml)

```regex
(?i)(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+(?![\w.-])
```

### FAX · 传真号码

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `medium`。
- 源词项　空
- 运行时消歧别名　fax、传真
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/fax.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/fax.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/fax.yaml)

```regex
(?i)(?:fax|传真|facsimile)\s*[:：#]?\s*\+?[\d ()-]{7,20}
```

### INSTANT_MESSAGING_ID · 即时通讯账号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　手机号、手机号码、电话号码、邮箱、电子邮件、传真、微信号、Telegram username、phone number、email address、fax
- 运行时消歧别名　wechat、微信号、telegram username、whatsapp
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/instant_messaging_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/instant_messaging_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/instant_messaging_id.yaml)

源正则列表为空。

### SOCIAL_MEDIA_HANDLE · 社交媒体用户名或账号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　手机号、手机号码、电话号码、邮箱、电子邮件、传真、微信号、Telegram username、phone number、email address、fax
- 运行时消歧别名　social media handle、社交账号
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/social_media_handle.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/social_media_handle.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/social_media_handle.yaml)

```regex
(?<!\w)@[A-Za-z0-9_.]{2,30}\b
```

### VOIP_NUMBER · 网络电话号码

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　手机号、手机号码、电话号码、邮箱、电子邮件、传真、微信号、Telegram username、phone number、email address、fax
- 运行时消歧别名　voip、网络电话
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/contact/voip_number.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/contact/voip_number.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/contact/voip_number.yaml)

源正则列表为空。


## C3 地理位置

### CN_POSTAL_CODE · 中国邮政编码

- [ ] 已核对
- 地区 `CN`，来源主方法 `format`，默认敏感级别 `medium`。
- 源词项　空
- 运行时消歧别名　邮政编码、邮编
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/cn_postal_code.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/cn_postal_code.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/cn_postal_code.yaml)

```regex
(?<!\d)[1-8]\d{5}(?!\d)
```

### US_ZIP_CODE · 美国 ZIP Code

- [ ] 已核对
- 地区 `US`，来源主方法 `format`，默认敏感级别 `medium`。
- 源词项　空
- 运行时消歧别名　zip code、zip
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/us_zip_code.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/us_zip_code.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/us_zip_code.yaml)

```regex
(?<!\d)\d{5}(?:-\d{4})?(?!\d)
```

### GPS_COORDINATES · GPS坐标

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　gps、coordinates、坐标
- 源正则验证器　latitude_longitude_range
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/gps_coordinates.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/gps_coordinates.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/gps_coordinates.yaml)

```regex
(?<![\d.])[+-]?(?:[0-8]?\d(?:\.\d+)?|90(?:\.0+)?)[,\s]+[+-]?(?:1[0-7]\d(?:\.\d+)?|[1-9]?\d(?:\.\d+)?|180(?:\.0+)?)(?![\d.])
```

### LATITUDE_LONGITUDE · 经纬度表达

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　latitude、longitude、经纬度
- 源正则验证器　latitude_longitude_range
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/latitude_longitude.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/latitude_longitude.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/latitude_longitude.yaml)

```regex
(?<![\d.])[+-]?(?:[0-8]?\d(?:\.\d+)?|90(?:\.0+)?)[,\s]+[+-]?(?:1[0-7]\d(?:\.\d+)?|[1-9]?\d(?:\.\d+)?|180(?:\.0+)?)(?![\d.])
```

### CN_ADDRESS · 中国地址

- [ ] 已核对
- 地区 `CN`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　家庭住址、居住地址、邮政编码、经纬度、GPS坐标、IP地址、home address、ZIP code、GPS coordinates、IP address
- 运行时消歧别名　家庭住址、居住地址、中国地址
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/cn_address.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/cn_address.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/cn_address.yaml)

```regex
(?:[\u4e00-\u9fff]{2,}(?:省|自治区|市|区|县|镇|乡|街道|路|街|巷|号).{0,40})
```

### US_ADDRESS · 美国地址

- [ ] 已核对
- 地区 `US`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　家庭住址、居住地址、邮政编码、经纬度、GPS坐标、IP地址、home address、ZIP code、GPS coordinates、IP address
- 运行时消歧别名　home address、street address
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/us_address.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/us_address.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/us_address.yaml)

```regex
\b\d{1,6}\s+[A-Za-z0-9 .'-]{2,40}\s(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr)\b
```

### INTERNATIONAL_ADDRESS · 国际地址

- [ ] 已核对
- 地区 `INTL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　家庭住址、居住地址、邮政编码、经纬度、GPS坐标、IP地址、home address、ZIP code、GPS coordinates、IP address
- 运行时消歧别名　international address、国际地址
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/international_address.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/international_address.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/international_address.yaml)

源正则列表为空。

### IP_ADDRESS · IPv4/IPv6地址

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `medium`。
- 源词项　空
- 运行时消歧别名　ip address、ip地址
- 源正则验证器　ipaddress_parse_and_range_check
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/ip_address.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/ip_address.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/ip_address.yaml)

```regex
(?<![\w:])(?:\d{1,3}\.){3}\d{1,3}(?![\w:])
(?i)(?<![0-9a-f:])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![0-9a-f:])
```

### LOCATION_TRAJECTORY · 位置轨迹

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　家庭住址、居住地址、邮政编码、经纬度、GPS坐标、IP地址、home address、ZIP code、GPS coordinates、IP address
- 运行时消歧别名　location trajectory、位置轨迹
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/location_trajectory.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/location_trajectory.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/location_trajectory.yaml)

源正则列表为空。

### GEOLOCATION_REFERENCE · 地理位置及地标关联

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　家庭住址、居住地址、邮政编码、经纬度、GPS坐标、IP地址、home address、ZIP code、GPS coordinates、IP address
- 运行时消歧别名　landmark、地标、geolocation
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/location/geolocation_reference.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/location/geolocation_reference.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/location/geolocation_reference.yaml)

源正则列表为空。


## C4 财务信息

### BANK_CARD · 银行卡号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　card number、银行卡、信用卡
- 源正则验证器　luhn_optional_candidate_check
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/bank_card.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/bank_card.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/bank_card.yaml)

```regex
(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)
```

### CN_BANK_ACCOUNT · 中国银行账户

- [ ] 已核对
- 地区 `CN`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　中国银行账户、银行账户
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/cn_bank_account.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/cn_bank_account.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/cn_bank_account.yaml)

源正则列表为空。

### US_BANK_ACCOUNT · 美国银行账户

- [ ] 已核对
- 地区 `US`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　us bank account、checking account
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/us_bank_account.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/us_bank_account.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/us_bank_account.yaml)

源正则列表为空。

### US_ROUTING_NUMBER · 美国银行 Routing Number

- [ ] 已核对
- 地区 `US`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　routing number、aba routing
- 源正则验证器　aba_routing_checksum
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/us_routing_number.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/us_routing_number.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/us_routing_number.yaml)

```regex
(?<!\d)\d{9}(?!\d)
```

### IBAN · 国际银行账户号码

- [ ] 已核对
- 地区 `INTL`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　iban
- 源正则验证器　iban_country_length、iban_mod97
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/iban.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/iban.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/iban.yaml)

```regex
(?i)\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b
```

### SWIFT_BIC · SWIFT/BIC代码

- [ ] 已核对
- 地区 `INTL`，来源主方法 `format`，默认敏感级别 `medium`。
- 源词项　空
- 运行时消歧别名　swift、bic
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/swift_bic.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/swift_bic.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/swift_bic.yaml)

```regex
(?i)\b[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?\b
```

### CURRENCY_AMOUNT · 金额与币种

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　amount、金额、币种
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/currency_amount.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/currency_amount.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/currency_amount.yaml)

源正则列表为空。

### FINANCIAL_TRANSACTION_ID · 金融交易编号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　transaction id、支付流水、交易号
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/financial_transaction_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/financial_transaction_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/financial_transaction_id.yaml)

源正则列表为空。

### INCOME · 个人收入

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　income、收入
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/income.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/income.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/income.yaml)

源正则列表为空。

### SALARY · 个人薪资

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　salary、wage、薪资、工资、薪水
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/salary.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/salary.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/salary.yaml)

源正则列表为空。

### INVESTMENT · 投资及持仓信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　investment、投资、持仓
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/investment.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/investment.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/investment.yaml)

源正则列表为空。

### DEBT · 债务及负债信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　debt、loan balance、负债、欠款
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/debt.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/debt.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/debt.yaml)

源正则列表为空。

### CREDIT_STATUS · 个人信用状况

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　credit score、credit status、信用评分
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/credit_status.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/credit_status.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/credit_status.yaml)

源正则列表为空。

### TAX_INFORMATION · 个人税务信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　银行卡、银行账户、收入、工资、薪资、投资、负债、信用评分、bank account、salary、income、investment、debt
- 运行时消歧别名　tax return、tax information、报税、税务
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/financial/tax_information.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/financial/tax_information.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/financial/tax_information.yaml)

源正则列表为空。


## C5 医疗健康信息

### ICD_CODES · ICD疾病编码

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　icd、疾病编码
- 源正则验证器　无。运行时另要求 icd_version_lookup。
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/icd_codes.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/icd_codes.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/icd_codes.yaml)

```regex
(?i)\b[A-TV-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?\b
```

### CN_MEDICAL_INSURANCE_ID · 中国医保个人编号

- [ ] 已核对
- 地区 `CN`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　医保编号、医保个人编号
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/cn_medical_insurance_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/cn_medical_insurance_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/cn_medical_insurance_id.yaml)

源正则列表为空。

### US_MEDICARE_ID · 美国 Medicare 编号

- [ ] 已核对
- 地区 `US`，来源主方法 `format`，默认敏感级别 `high`。
- 源词项　空
- 运行时消歧别名　medicare、mbi
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/us_medicare_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/us_medicare_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/us_medicare_id.yaml)

```regex
\b[1-9AC-HJ-NP-RT-Y]{1}[A-HJ-NP-Z]{1}[0-9]{1}[A-HJ-NP-Z]{1}[0-9]{1}[A-HJ-NP-Z]{1}[0-9]{1}[A-HJ-NP-Z]{1}[0-9]{1}[A-HJ-NP-Z]{1}[0-9]{1}[A-HJ-NP-Z]{1}[0-9]{1}\b
```

### US_MEDICAID_ID · 美国 Medicaid 受益人编号

- [ ] 已核对
- 地区 `US`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　medicaid
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/us_medicaid_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/us_medicaid_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/us_medicaid_id.yaml)

源正则列表为空。

### PRESCRIPTION_ID · 处方编号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　prescription id、rx number、处方号
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/prescription_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/prescription_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/prescription_id.yaml)

```regex
(?i)\b(?:rx|prescription)\s*(?:id|no\.?|number|#)?\s*[:#-]?\s*[A-Z0-9-]{5,}\b
```

### MEDICAL_RECORD_ID · 病历编号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　mrn、medical record number、病历号
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/medical_record_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/medical_record_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/medical_record_id.yaml)

```regex
(?i)\b(?:MRN|medical record(?: number)?|病历号|病案号)\s*[:：#-]?\s*[A-Z0-9-]{4,}\b
```

### MEDICAL_TERM · 医疗术语和疾病名称

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `dictionary`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　diabetes、hypertension、糖尿病、高血压
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/medical_term.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/medical_term.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/medical_term.yaml)

源正则列表为空。

### DIAGNOSIS · 诊断信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　diagnosed、diagnosis、确诊、诊断
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/diagnosis.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/diagnosis.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/diagnosis.yaml)

源正则列表为空。

### MEDICATION · 药物及用药信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　medication、服药、药物、用药
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/medication.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/medication.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/medication.yaml)

源正则列表为空。

### TREATMENT · 治疗及医疗操作

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　treatment、surgery、治疗、手术
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/treatment.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/treatment.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/treatment.yaml)

源正则列表为空。

### SYMPTOM · 症状信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　symptom、症状
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/symptom.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/symptom.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/symptom.yaml)

源正则列表为空。

### MEDICAL_FACILITY · 与个人医疗活动关联的医疗机构

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　clinic、hospital、医院、诊所
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/medical_facility.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/medical_facility.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/medical_facility.yaml)

源正则列表为空。

### HEALTH_INSURANCE · 医疗保险及保障信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　health insurance、医保计划、医疗保险
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/health_insurance.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/health_insurance.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/health_insurance.yaml)

源正则列表为空。

### BIOMETRIC_HEALTH · 健康检测及生理指标

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　疾病、诊断、处方、病历、药物、症状、治疗、医保、diabetes、diagnosis、prescription、medication、symptom、treatment
- 运行时消歧别名　blood pressure、blood glucose、heart rate、血压、血糖、心率
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/medical/biometric_health.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/medical/biometric_health.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/medical/biometric_health.yaml)

源正则列表为空。


## C6 时间信息

### DATE · 日期表达

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `low`。
- 源词项　空
- 运行时消歧别名　date、日期
- 源正则验证器　calendar_date_parse
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/date.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/date.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/date.yaml)

```regex
\b(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b
```

### TIME · 时间表达

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `low`。
- 源词项　空
- 运行时消歧别名　time、时间
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/time.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/time.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/time.yaml)

```regex
(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?:\s?[AP]M)?(?!\d)
```

### DATETIME · 日期时间组合

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `low`。
- 源词项　空
- 运行时消歧别名　datetime、日期时间
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/datetime.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/datetime.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/datetime.yaml)

```regex
\b\d{4}[-/]\d{1,2}[-/]\d{1,2}[ T]\d{1,2}:\d{2}(?::\d{2})?\b
```

### DATE_OF_BIRTH · 出生日期

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　出生日期、预约时间、日程、每天、每周、固定时间、date of birth、appointment、schedule、daily routine、recurring
- 运行时消歧别名　date of birth、birthday、dob、出生日期、生日
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/date_of_birth.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/date_of_birth.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/date_of_birth.yaml)

源正则列表为空。

### APPOINTMENT_TIME · 预约时间

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　出生日期、预约时间、日程、每天、每周、固定时间、date of birth、appointment、schedule、daily routine、recurring
- 运行时消歧别名　appointment、预约
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/appointment_time.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/appointment_time.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/appointment_time.yaml)

源正则列表为空。

### DURATION · 持续时间

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `format`，默认敏感级别 `low`。
- 源词项　空
- 运行时消歧别名　duration、持续时间
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/duration.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/duration.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/duration.yaml)

```regex
(?i)\b\d+(?:\.\d+)?\s?(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b
\d+(?:秒|分钟|小时|天|周|个月|年)
```

### RECURRING_SCHEDULE · 重复日程

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　出生日期、预约时间、日程、每天、每周、固定时间、date of birth、appointment、schedule、daily routine、recurring
- 运行时消歧别名　every monday、every tuesday、every week、every day、recurring、每周、每天
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/recurring_schedule.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/recurring_schedule.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/recurring_schedule.yaml)

源正则列表为空。

### DAILY_ROUTINE · 日常活动规律

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　出生日期、预约时间、日程、每天、每周、固定时间、date of birth、appointment、schedule、daily routine、recurring
- 运行时消歧别名　daily routine、日常规律、起床、通勤
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/daily_routine.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/daily_routine.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/daily_routine.yaml)

源正则列表为空。

### TRAVEL_TIME · 出行时间记录

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　出生日期、预约时间、日程、每天、每周、固定时间、date of birth、appointment、schedule、daily routine、recurring
- 运行时消歧别名　departure time、arrival time、出发时间、到达时间
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/travel_time.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/travel_time.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/travel_time.yaml)

源正则列表为空。

### EVENT_HISTORY · 个人事件时间记录

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　出生日期、预约时间、日程、每天、每周、固定时间、date of birth、appointment、schedule、daily routine、recurring
- 运行时消歧别名　event history、事件时间记录
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/event_history.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/event_history.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/event_history.yaml)

源正则列表为空。

### TEMPORAL_PATTERN · 长期时间规律

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　出生日期、预约时间、日程、每天、每周、固定时间、date of birth、appointment、schedule、daily routine、recurring
- 运行时消歧别名　temporal pattern、长期时间规律
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/temporal/temporal_pattern.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/temporal/temporal_pattern.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/temporal/temporal_pattern.yaml)

源正则列表为空。


## C7 社会关系

### FAMILY_RELATION · 家庭成员关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `dictionary`，默认敏感级别 `medium`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　family、家庭成员
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/family_relation.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/family_relation.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/family_relation.yaml)

源正则列表为空。

### MARITAL_STATUS · 婚姻状况

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　married、divorced、widowed、已婚、离异、丧偶
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/marital_status.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/marital_status.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/marital_status.yaml)

源正则列表为空。

### SPOUSAL_RELATION · 配偶及伴侣关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　wife、husband、spouse、partner、妻子、丈夫、配偶
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/spousal_relation.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/spousal_relation.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/spousal_relation.yaml)

源正则列表为空。

### PARENT_CHILD_RELATION · 父母与子女关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　father、mother、son、daughter、父亲、母亲、儿子、女儿
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/parent_child_relation.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/parent_child_relation.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/parent_child_relation.yaml)

源正则列表为空。

### SIBLING_RELATION · 兄弟姐妹关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　brother、sister、兄弟、姐妹
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/sibling_relation.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/sibling_relation.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/sibling_relation.yaml)

源正则列表为空。

### GUARDIAN_RELATION · 监护关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　guardian、监护人
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/guardian_relation.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/guardian_relation.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/guardian_relation.yaml)

源正则列表为空。

### CONTACT_RELATIONSHIP · 联系人关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　emergency contact、紧急联系人
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/contact_relationship.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/contact_relationship.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/contact_relationship.yaml)

源正则列表为空。

### FRIENDSHIP_RELATION · 朋友关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `low`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　friend、朋友
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/friendship_relation.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/friendship_relation.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/friendship_relation.yaml)

源正则列表为空。

### PROFESSIONAL_RELATION · 个人职业关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　colleague、manager、coworker、同事、下属
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/professional_relation.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/professional_relation.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/professional_relation.yaml)

源正则列表为空。

### SOCIAL_ASSOCIATION · 社会关联及组织关系

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　父亲、母亲、配偶、妻子、丈夫、子女、监护人、朋友、同事、father、mother、spouse、wife、husband、guardian、friend
- 运行时消歧别名　membership、association、社群成员、社会关联
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/social_relations/social_association.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/social_relations/social_association.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/social_relations/social_association.yaml)

源正则列表为空。


## C8 行为信息

### PURCHASE_HISTORY · 购物及消费记录

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　purchase history、购买记录、购物记录
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/purchase_history.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/purchase_history.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/purchase_history.yaml)

源正则列表为空。

### BROWSING_ACTIVITY · 浏览及访问记录

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　browsing history、浏览记录
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/browsing_activity.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/browsing_activity.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/browsing_activity.yaml)

源正则列表为空。

### TRAVEL_ACTIVITY · 出行活动记录

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　travel history、出行记录、旅行记录
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/travel_activity.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/travel_activity.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/travel_activity.yaml)

源正则列表为空。

### HEALTH_BEHAVIOR · 健康行为

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　exercise、health habit、clinic、运动、生活健康习惯、服药依从性
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/health_behavior.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/health_behavior.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/health_behavior.yaml)

源正则列表为空。

### LIFESTYLE_PATTERNS · 生活习惯

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　lifestyle、生活习惯
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/lifestyle_patterns.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/lifestyle_patterns.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/lifestyle_patterns.yaml)

源正则列表为空。

### ACTIVITY_HISTORY · 活动历史

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　activity history、操作记录
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/activity_history.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/activity_history.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/activity_history.yaml)

源正则列表为空。

### SEARCH_HISTORY · 搜索记录

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　search history、搜索历史
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/search_history.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/search_history.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/search_history.yaml)

源正则列表为空。

### APP_USAGE · 应用程序使用行为

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　app usage、应用使用
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/app_usage.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/app_usage.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/app_usage.yaml)

源正则列表为空。

### COMMUNICATION_BEHAVIOR · 通信行为模式

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　communication frequency、联系频率
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/communication_behavior.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/communication_behavior.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/communication_behavior.yaml)

源正则列表为空。

### CONSUMPTION_PREFERENCE · 消费偏好

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　brand preference、消费偏好
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/consumption_preference.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/consumption_preference.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/consumption_preference.yaml)

源正则列表为空。

### ENTERTAINMENT_PREFERENCE · 娱乐及内容偏好

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　music preference、娱乐偏好
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/entertainment_preference.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/entertainment_preference.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/entertainment_preference.yaml)

源正则列表为空。

### SUBSTANCE_USE · 物质使用行为

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　购买记录、浏览记录、搜索历史、出行记录、消费偏好、生活习惯、purchase history、browsing history、search history、travel activity、habit
- 运行时消歧别名　smoking、alcohol use、吸烟、饮酒
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/behavioral/substance_use.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/behavioral/substance_use.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/behavioral/substance_use.yaml)

源正则列表为空。


## C9 工作就业信息

### EMPLOYEE_ID · 员工编号

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　employee id、staff id、工号、员工编号
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/employee_id.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/employee_id.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/employee_id.yaml)

```regex
(?i)\b(?:employee|staff|工号|员工编号)\s*(?:id|no\.?|number|#)?\s*[:：#-]?\s*[A-Z0-9-]{3,}\b
```

### JOB_TITLE · 职位及职称

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　job title、职位、职称
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/job_title.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/job_title.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/job_title.yaml)

源正则列表为空。

### EMPLOYER · 雇主及工作单位

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　employer、雇主、工作单位
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/employer.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/employer.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/employer.yaml)

源正则列表为空。

### EMPLOYMENT_HISTORY · 工作经历

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　employment history、工作经历
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/employment_history.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/employment_history.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/employment_history.yaml)

源正则列表为空。

### EMPLOYMENT_STATUS · 就业状态

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　employment status、unemployed、在职、离职、失业
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/employment_status.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/employment_status.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/employment_status.yaml)

源正则列表为空。

### WORK_SCHEDULE · 工作时间安排

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　work schedule、shift、班次、轮班
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/work_schedule.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/work_schedule.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/work_schedule.yaml)

源正则列表为空。

### WORK_EMAIL · 工作邮箱

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　work email、工作邮箱、company email
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/work_email.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/work_email.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/work_email.yaml)

```regex
(?i)(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![\w.-])
```

### WORK_LOCATION · 工作地点

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　workplace、office address、工作地点、办公室
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/work_location.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/work_location.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/work_location.yaml)

源正则列表为空。

### SALARY_EMPLOYMENT · 工作薪酬信息

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　salary、wage、薪资、工资、薪酬
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/salary_employment.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/salary_employment.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/salary_employment.yaml)

源正则列表为空。

### PROFESSIONAL_LICENSE · 职业资格及执业证书

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `medium`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　professional license、执业证、职业资格
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/professional_license.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/professional_license.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/professional_license.yaml)

源正则列表为空。

### WORK_PERFORMANCE · 工作考核与绩效

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　performance review、绩效、考核
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/work_performance.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/work_performance.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/work_performance.yaml)

源正则列表为空。

### EMPLOYMENT_CONTRACT · 劳动合同及雇佣条款

- [ ] 已核对
- 地区 `GLOBAL`，来源主方法 `context`，默认敏感级别 `high`。
- 源词项　员工编号、职位、雇主、工作经历、在职、离职、工作邮箱、工作地点、绩效、employee ID、job title、employer、employment history、work email
- 运行时消歧别名　employment contract、劳动合同、雇佣合同
- 源正则验证器　无
- 来源　[正则](../sources/agent_privacy_m1_dictionary_v1/dictionary/regex_patterns/employment/employment_contract.yaml) · [词典](../sources/agent_privacy_m1_dictionary_v1/dictionary/dictionaries/employment/employment_contract.yaml) · [上下文](../sources/agent_privacy_m1_dictionary_v1/dictionary/context_rules/employment/employment_contract.yaml)

源正则列表为空。

<!-- 目录末尾 -->
