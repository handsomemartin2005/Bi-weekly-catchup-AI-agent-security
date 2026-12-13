# Data Schema — Design Package

核心契约 `1.0.0-design.2`；工程 `0.2.0`；更新 2026-11-18。核心 Pydantic/JSON Schema 不变；新增独立 `experiment.schema.json`，定义 StudyCase/GoldField/FrozenProtocol/CalibrationProtocol，不重定义 C1–C9 或核心模块状态。回归见 `../artifacts/workflow/gate.json`。

`PYDANTIC_MODELS.md` 是已批准的设计蓝图。用户继续工程实施后，Phase 0 已将代码块原样迁入 `../agent_privacy/schemas/models.py`；正式包直接导入原生代码，不执行 Markdown。接口版本仍为 design.2；原 JSON Schema 未变。新增来源文件类型位于 `source_models.py`，仅服务 loader，不改 M1 原始规则格式。

`agent_privacy.schema.json` 是 Draft 2020-12 机器可读契约 bundle，`$defs` 包含模型；根 `oneOf` 允许 NormalizedResponse、ResponsePlan、SafeResponse、RequestMoreRequest、ExperimentEpisode、OptimizationResult、PipelineManifest 七类入口。其余模型通过 `$defs` 独立验证；不得把根 bundle 误作任意模块的唯一 response type。导出模式为 `validation`，wire 格式统一 JSON；UUID/datetime 的 Python strict 验证与 JSON 输入语义不完全相同，Phase 0 必须测试两条路径。

## 1. 基础约束

- 所有结构默认 `extra=forbid / strict=True / validate_default=True / allow_inf_nan=False / frozen=True / hide_input_in_errors=True`。frozen 不是深度不可变存储或权限隔离；写入 Store 后另行 hash/不可变快照。
- 版本字段必填；null 仅表示不适用；M1 源文件 `schema_version=1.0` 与本契约版本不是同一含义。
- IDs 为 UUID；SecureRef 为 256-bit 随机 token 的 base64url 不透明形式（前缀 `sr_`）；这只是提出的编码约定，安全依赖服务端授权、TTL、类型和用途检查，不能以“符合正则”判可读。
- JSON Pointer 为内部原始位置；键名/路径也可能敏感，不能写普通日志。定位只做精确解析，不支持 glob/regex/wildcard selection；request_more MVP 仅 field_id。
- 置信度/分数在尚无校准时允许显式 null，不能凭空用 0 或 1 填未知。所有 N、τ、α、权重、预算、时间/大小上限属于版本化配置，不由模型默认生成科研参数。
- Detection span 是原始 Unicode code point `[start,end)`；无可定位 span 时显式 null，并通过 evidence_ref 解释，不捏造坐标。

## 2. 原文与表示

FieldRecord 只有 value_ref，没有 raw_value；DetectionRecord 只有 source_text_ref/受限 evidence，没有 matched_text。标准化值另外保存 NormalizedCopyRecord，关联原字段、转换版本、完整性与 offset_map_ref。Raw Store 保留一份原始响应，各字段引用可指向其片段；不为了每个字段重复复制原文。

DetectionRecord 新增独立 `candidate_status`、`confirmation_status`、`confirmation_basis`、`subcategory_confirmation_evidence`、`disambiguation_version`、`required_validator_ids`、`confirmation_reason_codes`。原 validation_status 的枚举保持不变，尤其 CONTEXT_CONFIRMED 只是原证据状态，不能直接当最终 CONFIRMED。仅关键词/共现、缺子类证据/消歧版本、必需 validator 未 PASS 时不能确认；UNKNOWN 不作为阴性标签。required_validator_ids 须由固定规则/manifest 决定，不能由调用者省略以绕过。

PipelineManifest 是独立 overlay 的形状契约，登记源 policy/manifest、6 阶段、8 个 cross、4 份 validator 文件及全部声明/被引用 ID；实现版本与定义版本分开，缺来源明确 null。原始 source 的 YAML 格式和分类未迁移。

Agent-facing SafeResponse.payload 只能是 Broker 重建值；允许 JSON 值类型并不意味着任意 JSON 都安全。source_map、sufficiency_evidence_ref、continuation_token_ref、原始 refs 留在可信侧。SafeResponse 中的 opaque continuation_token 与 Store SecureRef 是不同命名空间，不能互换。

## 2a. M11 无证据与合成证据门禁

新增 ModuleResult 状态 EVIDENCE_UNAVAILABLE 及 OptimizationResult。ResponsePlan 新增 plan_status、evidence_origin、evidence_status，sufficiency_evidence_ref 从必填非空引用调整为必填可空，以诚实表达无证据：

| 输入证据 | OptimizationResult | ResponsePlan | 可进入 Enforcer 执行吗 |
|---|---|---|---|
| 无 M9 证据 | EVIDENCE_UNAVAILABLE | CANDIDATE_ONLY / NONE / EVIDENCE_UNAVAILABLE；evidence ref=null | 否 |
| 明确合成夹具 | SYNTHETIC_TEST_ONLY | CANDIDATE_ONLY / SYNTHETIC_TEST / SYNTHETIC_TEST_ONLY | 否 |
| 实际 M9 整组合证据通过 | READY_FOR_ENFORCEMENT | READY_FOR_ENFORCEMENT / M9_SANDBOX / M9_SUPPORTED | 仅可送独立核验，仍不是直接执行许可 |
| M9 不通过/不确定 | NO_FEASIBLE_PLAN 或 INCONCLUSIVE（无其他可行组合时） | 无计划或 CANDIDATE_ONLY | 否 |

所有 CANDIDATE_ONLY 计划 assurance=INCONCLUSIVE、continuation_token_ref=null。SufficiencyEvidence 必填 evidence_origin=M9_SANDBOX|SYNTHETIC_TEST；模拟 trial/LCB 只用于逻辑测试，不计实际运行或实验。Pydantic 局部 validator 与导出 JSON Schema 的条件约束阻止未标来源/合成证据计划升级；实际 provenance、LCB/fingerprint/版本/策略仍由 Broker 独立读取可信 Store 核验，不能只信任字符串。

## 3. 必须由语义验证器/Enforcer 执行的约束

JSON Schema 能验证形状、required、enum、数值范围与部分格式，不能证明以下性质；Pydantic 也不能代替权限和环境验证：

1. Tree 无环、parent/children 双向一致、同 response、节点唯一、每个 FIELD 有恰当 FieldRecord；registry ID/source_path 一致；数组实例不合并。
2. SecureRef 是否已授权/正确 mission/type/version/integrity/TTL，以及原文唯一/不可变；UUID 格式不提供对象真实性。
3. 原始输出契约 binding、undeclared 保留、schema_required 与 task necessity 的语义分离。
4. 图谱 provenance 来源可信、推断边不覆盖声明边、matching 优先级/版本/冲突处理。
5. necessity 的下游 paths/组约束是否由证据支持；Canary 阴性不得推导 UNNECESSARY。
6. 十种表示参数与候选/spec/输出 schema 一致；计划完整覆盖字段、字段/组无重复冲突；ALLOW/TRANSFORM/WITHHOLD/DROP 与 representation 对应。
7. 整份候选组合、task/workflow/checkpoint/known-state/versions/环境/seed/预算 fingerprint 与 SufficiencyEvidence 一致；n/k/LCB 数学与独立重复假设；inconclusive 不变成 PASS。
8. 预算原子提交/累计披露与 linkability、token scope/nonce/TTL/幂等、真实副作用阻断、最终环境状态 oracle。
9. 转换结果无未许可原文/重复别名/错误/URL/摘要旁路；JSON Schema 不能给出语义无泄露证明。

`PYDANTIC_MODELS.md` 中少量 validator 只是第一层局部关系检查；Phase 0/1/3/4 按上表实现各责任方的 semantic validation，不在任意模型 validator 中偷偷访问网络或执行工具。

## 4. 模型组与模块对应

| 责任方 | 模型组 |
|---|---|
| 通用/Store | StrictModel、Versioned、AccessContext、Evidence、Span、ModuleFailure/ModuleResult、NormalizedCopyRecord |
| M2/M1 | ResponseEnvelope、StructureNode/Tree、FieldRecord/Registry、ValidatorResult、DetectionRecord/Registry、NormalizedResponse；PipelineManifest、SourceFileRegistration、CrossRuleRegistration、ValidatorFileRegistration、ValidatorRegistration、PipelineSafeguards |
| M3 | ToolIdentity、SchemaField、BehaviorContract、ToolContract、ContractBindingItem/Binding、ContractValidationReport、ResolvedContract |
| M4/M5 | GraphNode/Edge/Snapshot、MatchedField/Subgraph |
| M6 | SuccessCondition、ActionSpec、KnownFact/State、TaskSpec、WorkflowState、DependencyNode/Edge、NecessityItem/Assessment、PolicySnapshot、BudgetLedger |
| M7 | CanaryManifest、CanaryEvent、CanarySummary |
| M8 | 十种 tagged TransformParameters、RepresentationSpec/Candidate、CandidateSet/Combination |
| M9 | CheckpointManifest、EvaluationSpec、SandboxRun、SufficiencyEvidence |
| M10 | PrivacyCostVector、CandidateCost、CostAssessment |
| M11/Broker | OptimizationInput、OptimizationResult、FieldDecision、GroupDecision、RecoveryPolicy、ResponsePlan、SafeResponse、EnforcementReceipt |
| Recovery/Audit | RequestMoreRequest、DisclosureRecord、RecoveryResult、AuditEvent |
| Experiments | ExperimentEpisode（不预填成功率或实验数） |

## 5. 版本、迁移与检查结果

本次版本由 design.1 升至 design.2，旧文件快照保存在 `../docs/history/design.1/`。旧计划缺来源/状态，不能填默认 M9_SANDBOX 后变为可执行；应按新版本重建并重新验证。旧检测记录的 CONTEXT_CONFIRMED 不能自动迁为最终 CONFIRMED，须重跑消歧；无足够证据则 UNKNOWN。源规则/Policy 不迁移，原测试预期不改。Phase 0 建正式迁移与锁文件；未知版本停止自动放行。

旧 `DESIGN_VALIDATION.json` 是 design.2 审阅阶段记录，已保留历史快照。当前正式包证据见 `../artifacts/phase0/gate.json`：82 个基础模型、15 个类型化结果、98 个定义与旧 Schema 一致，相关契约与源码迁移回归已纳入 220 项 Phase 0 测试。JSON wire 入口先进行 Schema 检查，再进行 Pydantic 局部关系检查，以拒绝 JSON true 与数字 1 混淆等输入；该校验仍不具有授权/放行能力。M1–M11 完整模块及实验状态不因此升级。

## 0.2.0 运行时与实验准备附录

核心 models.py/PYDANTIC_MODELS.md/agent_privacy.schema.json 保持 design.2 parity。experiment.schema.json 是独立 bundle，逐个定义 StudyCase、GoldField、FrozenProtocol、CalibrationProtocol；严格 extra=forbid/strict/finite，不把冻结协议模板中的 false/null 当作可执行批准。

M9 私有 receipt、完整观测、Store 元数据与 recovery 原子绑定由受信运行时进一步核验，见 RUNTIME_PRIVATE_RECORDS.md；它们不会塞进 SafeResponse.payload。JSON Schema 合法从来不意味着授权或任务充分。

实验执行前必须验证 dataset/code/config hash、独立 seeds、repetition/compute budget 和明确执行标志；默认 dry-run。正式 episode 与模块记录/CSV/失败分析准备就绪，但本轮未生成正式结果。
