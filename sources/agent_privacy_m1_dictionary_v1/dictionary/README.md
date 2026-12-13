# Agent Privacy — M1 Sensitive Information Dictionary (v1.0.0)

本目录是 C1–C9 敏感信息分类与检测规则的初始可运行基线。规则文件采用 YAML 1.2 兼容的 JSON 子集序列化，可由常见 YAML parser 读取。

## 结构
- `manifest.yaml`: 唯一规则注册表，列出所有 C1–C9 二级类别及规则路径。
- `regex_patterns/`: 格式候选识别。
- `dictionaries/`: 术语、别名和词汇候选。
- `context_rules/`: 个人关联、语义上下文和负向上下文。
- `cross_category/`: 跨类别关联候选。
- `validators/`: 确定性格式/校验算法说明。

每个二级类型在 regex、dictionary、context_rules 下均有独立文件；对不适合正则的语义类别，`patterns` 为空数组，明确交由词典和上下文规则处理。

## 分类原则
C1 Identity；C2 Contact；C3 Location；C4 Financial；C5 Medical；C6 Temporal；C7 Social Relations；C8 Behavioral；C9 Employment。

一级类别稳定，二级类型可版本化扩展。允许多标签；不确定时保留 UNKNOWN/候选状态，不强制归类。

## 重要限制
1. 这是 v1.0 初始规则库，不是覆盖所有国家、地区、格式和语言的完备PII检测器。
2. 正则匹配只产生候选，不证明真实身份、账户存在或信息敏感。
3. 日期、金额、地址、医院名称、组织名称等必须结合个人关联上下文。
4. 空正则列表是有意设计，不得为了“每类都有 regex”而添加高误报规则。
5. 对 US driver license、银行账号、国际证件等高度地区化格式，采用上下文候选和后续地区插件，不使用伪通用正则。
6. 生产使用前必须用真实但脱敏/合成的项目语料评估 precision、recall、FPR、FNR。
7. 日志只记录 rule_id、field_id、span、置信度和验证状态，不记录明文敏感值。
8. 对规则进行版本控制；变更时更新 manifest version 和测试集。

## 推荐检测输出
`category`, `subcategory`, `rule_id`, `method`, `span_start`, `span_end`, `validation_status`, `confidence`, `evidence_ref`。

## 版本
M1 Dictionary v1.0.0 — category and rule-file baseline.
