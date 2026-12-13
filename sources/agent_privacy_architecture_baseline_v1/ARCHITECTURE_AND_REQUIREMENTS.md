# Agent Privacy：完整系统架构与研发需求基线

- 文档版本：`1.0.0`
- 状态：**Architecture Baseline / Codex Implementation Handoff**
- 日期：2026-11-17
- 项目名称：Agent Privacy — Task-Conditioned Minimum Sufficient Tool Response
- 核心方向：可信 Broker 在 Tool → Agent 边界截获工具完整响应，在不破坏多步任务最终状态正确性的前提下，选择最低隐私暴露的充分响应。

> 本文是供 Codex 阅读和实现的统一设计基线。M1、M2 已有用户确认的设计决策；M3–M11 是本文件给出的完整目标架构与默认实现决策。它们属于待工程验证的设计冻结版本，不代表代码或实验已经完成。若实现中发现接口或安全约束不可满足，应先提交偏差说明，不得静默改变方法定义。

---

# 1. 项目目标与研究边界

## 1.1 总目标

构建一个位于 Agent 与工具执行器之间的可信 Broker。工具执行完成后，完整 Tool Response 首先进入 Broker 隔离区；Optimizer 根据任务目标、当前工作流状态、工具契约、已知信息、隐私策略和预算，为字段或字段组选择表示；Broker 校验 ResponsePlan，并从受控原始数据重新构建唯一允许进入 Agent 上下文的 `safe_response`。

系统优化的不是 token 数量，而是进入 Agent 上下文、并可能进一步传播到后续工具、memory、handoff、日志或最终输出的信息。

## 1.2 研究问题

给定任务 `T`、当前工作流状态 `W_t`、工具契约 `C_t`、原始响应 `X_t`、已知披露状态 `K_t` 和策略预算 `B_t`，系统选择响应表示 `R_t`，使：

1. 任务仍可继续；
2. 最终环境状态保持正确；
3. 满足结构、权限和安全硬约束；
4. 隐私暴露与恢复交互成本尽可能低。

目标形式：

\[
\min_{\pi} \; C_{\mathrm{privacy}}(\pi) + \lambda C_{\mathrm{recovery}}(\pi)
\]

约束：

\[
LCB\big(P(\text{final state correct}\mid \pi)\big) \ge \tau
\]

并满足 Schema 合法、Contract 合法、策略合法、预算合法、无原文旁路。`LCB` 表示成功概率的保守下置信界。MVP 可先用重复运行的经验下界实现，不声称对任意任务有普遍形式化证明。

## 1.3 范围内

- Tool Executor → Broker → Agent 的响应边界；
- JSON / 结构化 Tool Result，嵌套对象、数组、分页、结构化文本；
- 字段级和字段组级分析；
- 敏感信息识别、结构规范化、工具契约解析；
- 离线关系图谱和在线匹配；
- workflow-aware necessity；
- Enhanced Canary 测量；
- 多种候选表示与隐私成本优化；
- Sandbox、反事实执行、Checkpoint Replay；
- 有预算的 `request_more`；
- Broker 强制重建和旁路检查；
- 可复现实验、日志、指标和基准任务。

## 1.4 暂不纳入

- 通用 GUI Accessibility Tree 最小化；
- Agent → Tool 参数重写作为主要保护方向；
- 任意图像、音频、视频的多模态内容最小化；
- 无结构的任意长文本 token 级最小化；
- 对所有外部模型输出作完备语义泄露证明；
- 恶意操作系统、Broker 主机失陷、恶意 LLM Provider 等超出部署信任边界的攻击。

---

# 2. 总体架构

## 2.1 系统主链路

```mermaid
flowchart TB
  U[User Task] --> A[Agent / Planner]
  A --> TE[Tool Executor]
  TE -->|Raw Tool Response| B[Trusted Broker / Gateway]
  subgraph TBX[Trusted Boundary]
    B --> VA[Response Capture & Quarantine]
    VA --> M2[M2 Normalizer]
    M2 --> M1[M1 Sensitive Detection]
    M2 --> M3[M3 Tool Schema & Contract]
    M1 --> M4[M4 Offline Knowledge Graph]
    M3 --> M5[M5 Online Graph Matching]
    M4 --> M5
    M5 --> M6[M6 Workflow-aware Necessity]
    M6 <--> M7[M7 Enhanced Canary Telemetry]
    M6 --> M8[M8 Representation Library]
    M8 --> M9[M9 Sandbox & Checkpoint Replay]
    M9 --> M10[M10 Privacy Cost Model]
    M10 --> M11[M11 Constrained Optimizer]
    M11 --> RP[ResponsePlan]
    RP --> ENF[Broker Validation & Enforcer]
    VA --> ENF
    ENF --> SR[Safe Response Reconstruction]
  end
  SR -->|Only permitted response| A
  A -->|request_more| B
  A --> DONE[Task Completion]
  M9 -. offline calibration .-> M6
  M9 -. offline calibration .-> M10
```

## 2.2 信任边界原则

1. 原始工具响应必须先进入 Broker 隔离区，不能先写入 Agent 对话历史。
2. Optimizer 只在受信运行环境内访问受控数据引用。
3. Optimizer 输出 `ResponsePlan`，不能直接把任意文本写入 Agent。
4. Broker 必须根据原始数据和计划重建 `safe_response`。
5. 不支持拦截并强制替换响应的工具标记为 `UNPROTECTED`，不得在受保护任务中旁路执行。
6. `request_more` 必须回到同一 Broker，经过相同权限、必要性、成本和预算检查。
7. 普通日志不得保存敏感值明文。

## 2.3 模块总览

| 顺序 | 模块 | 核心职责 | 主要输出 |
|---|---|---|---|
| M1 | Regex 字符库与敏感信息分类 | 发现敏感信息候选及上下文证据 | Detection Records |
| M2 | Normalized Data Schema | 将原始响应规范化为树和字段注册表 | Envelope / Tree / Field / Detection |
| M3 | Tool Schema 与 Tool Contract | 理解工具结构、语义、约束和行为 | Resolved Contract / Binding |
| M4 | 离线异构知识图谱构建 | 离线构建字段、语义、敏感性和依赖关系 | Versioned Knowledge Graph |
| M5 | 在线图匹配与关系推断 | 将当前字段绑定到图谱节点并推断局部关系 | Matched Subgraph |
| M6 | Workflow-aware Necessity Analysis | 判断当前任务与后续工作流是否需要字段 | Necessity / Dependency Assessment |
| M7 | Enhanced Canary | 测量字段传播、变形和行为依赖 | Exposure / Leakage Telemetry |
| M8 | Representation Library | 为字段或字段组生成安全表示候选 | Candidate Representations |
| M9 | Sandbox 与 Checkpoint Replay | 对候选表示进行反事实执行和复用前缀 | Sufficiency Evidence |
| M10 | Privacy Cost Model | 估算不同表示的隐私和交互成本 | Cost Vector / Score |
| M11 | Optimization Decision 与 ResponsePlan | 在硬约束下选择最低成本充分表示 | ResponsePlan / Safe Response Request |

---

# 3. 跨模块数据契约

所有模块必须围绕稳定 ID 和版本化对象交互。不得在不同模块重复创造互不兼容的字段 ID。

## 3.1 核心对象

### ResponseEnvelope（M2）

- `response_id: UUID`
- `mission_id: UUID`
- `tool_name: string`
- `tool_call_id: string`
- `received_at: datetime`
- `source_format: JSON | XML | TEXT | OTHER`
- `schema_version: string`
- `raw_payload_ref: opaque secure reference`
- `normalization_status: enum`
- `content_hash: string`
- `tool_contract_ref: optional reference`

### StructureTree（M2）

每个节点：
- `node_id`
- `response_id`
- `parent_node_id`
- `node_type: OBJECT | ARRAY | FIELD`
- `key`
- `field_id: optional`
- `children: node_id[]`
- `array_index: optional`

### FieldRegistry（M2）

- `field_id`
- `response_id`
- `node_id`
- `source_path`
- `parent_path`
- `original_name`
- `canonical_name | UNKNOWN`
- `value_ref`（受控存储引用，不保存明文）
- `data_type`
- `language`
- `region`
- `normalization_status`
- `schema_binding_ref: optional`
- `contract_binding_ref: optional`

数组中每个实际元素均独立注册；同名字段不合并。

### DetectionRegistry（M2）

- `detection_id`
- `field_id`
- `rule_id`
- `category: C1...C9 | UNKNOWN`
- `subcategory`
- `detection_method: REGEX | DICTIONARY | CONTEXT | CROSS_FIELD`
- `validation_status`
- `span_start`
- `span_end`
- `source_text_ref`
- `confidence`
- `evidence`

### TaskSpec（M6 输入）

- `mission_id`
- `user_goal`
- `success_conditions`
- `constraints`
- `current_step`
- `known_facts`
- `pending_actions`
- `candidate_next_actions`
- `task_context_ref`
- `task_spec_version`

### WorkflowState（M6/M9 输入）

- `workflow_id`
- `step_id`
- `step_index`
- `prior_tool_calls`
- `observed_state`
- `completed_conditions`
- `pending_conditions`
- `state_snapshot_ref`
- `checkpoint_id`

### ResponsePlan（M11 输出）

- `plan_id`
- `response_id`
- `mission_id`
- `tool_call_id`
- `plan_version`
- `field_decisions[]`
- `group_decisions[]`
- `withheld_paths[]`
- `confidence`
- `assurance`
- `reason_codes[]`
- `recovery_policy`
- `continuation_token_ref`
- `source_map_ref`
- `privacy_cost`
- `recovery_cost`
- `sufficiency_evidence_ref`
- `policy_version`
- `graph_version`
- `contract_version`

每条 `field_decision`：
- `field_id`
- `source_path`
- `representation_id`
- `decision: ALLOW | TRANSFORM | WITHHOLD | DROP`
- `transformation_parameters`
- `necessity_score`
- `sensitivity_labels[]`
- `confidence`
- `reason_codes[]`

## 3.2 Secure Reference 与规范化副本

采用 M2 已确定的 Secure Reference 原则：
- 原始响应在受控存储中只保存一份不可变副本；
- `value_ref` 是不透明引用，不可通过猜测 ID 读取；
- 标准化值允许在受控存储中保存版本化副本；
- 标准化副本必须关联原始字段、转换规则版本和内容完整性信息；
- 明文不得进入常规日志、指标标签或错误消息；
- 所有读取都经过授权接口并审计。

## 3.3 版本兼容

所有模块输出必须包含：
- `schema_version`
- `rule_version`
- `contract_version`
- `graph_version`
- `model_version`（若使用模型）
- `policy_version`

版本不兼容时采取保守策略：停止自动放行，转为 `WITHHELD` 或人工/受限恢复。

---

# 4. M1–M11 模块详细需求

# M1 — Regex Dictionary & Sensitive Information Taxonomy

## 目标
对工具响应中的敏感信息进行候选识别，建立稳定的 C1–C9 分类体系。

## 固定一级类别

| ID | Category | 中文 | 主要范围 |
|---|---|---|---|
| C1 | Identity | 身份标识 | 身份证、护照、驾照、SSN、身份编号 |
| C2 | Contact | 联系方式 | 手机、固定电话、邮箱、传真、即时通讯账号 |
| C3 | Location | 地理位置 | 地址、邮编、GPS、IP、位置轨迹 |
| C4 | Financial | 财务信息 | 银行卡、账户、收入、交易、投资、负债 |
| C5 | Medical | 医疗健康 | 疾病、诊断、药物、病历、医保、健康指标 |
| C6 | Temporal | 时间信息 | 出生日期、预约、日程、时间规律 |
| C7 | Social Relations | 社会关系 | 家庭、婚姻、监护、联系人、社会关联 |
| C8 | Behavioral | 行为信息 | 消费、浏览、搜索、出行、生活习惯 |
| C9 | Employment | 工作就业 | 员工编号、职位、雇主、工资、工作经历 |

## 实现结构
`dictionary/manifest.yaml`
- `regex_patterns/<category>/`
- `dictionaries/<category>/`
- `context_rules/<category>/`
- `cross_category/`
- `validators/`

每个二级类型独立 YAML 文件。采用多标签分类；一级类别固定，二级类别可版本化扩展。组织/企业标识、教育记录、政治/宗教/人口属性暂不强行塞入 C1–C9，作为扩展分类管理。

## 识别流水线
1. Regex candidate matching；
2. Dictionary candidate matching；
3. Context disambiguation；
4. Deterministic validation；
5. Cross-category linkage；
6. 输出 DetectionRegistry。

## 关键约束
- 匹配不等于敏感性确认；
- 格式校验通过不代表身份真实或账户有效；
- 普通日期、金额、地址、医院名不自动判为个人敏感信息；
- 必须记录证据 span 和 rule ID；
- 不记录明文日志；
- 低置信度保留候选/UNKNOWN，不强制分类。

## 验收
- manifest 中所有文件路径均存在；
- 所有 YAML 均可解析；
- 正负测试样例均可运行；
- 统计各类 precision、recall、FPR、FNR；
- 多标签和 UNKNOWN 行为正确。

# M2 — Normalized Data Schema

## 目标
将 JSON/XML/TEXT 等工具返回规范化为可定位、可引用、可审计的数据结构。

## 已确定决策
- Tree + Flat Registry；
- 原始值在 Secure Storage；
- 规范化对象通过 Secure Reference 访问；
- ResponseEnvelope、StructureTree、FieldRegistry、DetectionRegistry 四个核心对象；
- 数组元素独立 field_id；
- 保留 original_name、source_path；
- canonical_name 允许 UNKNOWN；
- 多个检测记录可以关联同一个字段。

## 处理流程
Capture → Quarantine → Parse → Tree Build → Field Registration → Detection Binding → Hash & Version → Output.

## 验收
- 嵌套对象、数组、null、空值、分页和错误响应均可规范化；
- 重建前后结构可比对；
- field_id 唯一；
- source_path 可准确定位；
- 敏感值不出现在普通日志；
- 原始响应不可变；
- 标准化副本可追溯。

# M3 — Tool Schema & Tool Contract

## 目标
理解工具输入/输出结构、字段语义、关系约束和执行行为，为 M4/M5/M6 提供工具上下文。

## 核心对象
1. `ToolRegistry`：tool_id、name、provider、protocol、version、trust metadata；
2. `ToolSchema`：input schema、output schema、required/optional、types、enum、nullable、array/object；
3. `ToolContract`：字段语义、单位、精度、业务含义、字段间约束、分页、错误和副作用语义；
4. `ContractBinding`：将 Tool Contract 字段定义映射到 M2 实际 field_id；
5. `ContractValidationReport`：声明结构与实际响应的差异。

## 双模式加载
- Declared Contract 优先：OpenAPI、JSON Schema、MCP metadata、开发者声明；
- Inferred Contract 备用：从响应结构推断字段路径、数据类型、数组模式和统计特征；
- 推断结果必须标记 `INFERRED`、来源、置信度和时间；
- 不得从字段名或单次样本臆断业务语义、必要性或安全保证。

## 字段元数据
`tool_id`, `schema_version`, `field_path`, `type`, `required`, `nullable`, `enum`, `semantic_description`, `unit`, `precision`, `sensitivity_hint`, `dependency_constraints`, `source: DECLARED | INFERRED`, `confidence`.

## 关键区分
`Schema Required != Task Necessary`。工具契约只描述工具结构和语义约束；当前任务必要性由 M6 判断。

## 行为契约
可描述数据新鲜度、分页、错误结构、幂等性、副作用、重试语义。未知行为必须标记 UNKNOWN，不能默认安全重试。

## 验收
- 至少支持 JSON Schema/OpenAPI 的核心子集；
- 声明与推断来源可区分；
- 字段 binding 覆盖率可统计；
- 未声明字段保留并标记 `UNDECLARED_FIELD`；
- Schema/Contract mismatch 产生报告；
- 不把 required 字段自动标记为必要。

# M4 — Offline Heterogeneous Knowledge Graph Construction

## 目标
在离线阶段建立可复用的异构知识图谱，描述字段语义、敏感类别、工具契约、字段依赖和跨任务关系，为在线匹配提供先验。

## 节点类型
- `Tool`
- `ToolVersion`
- `SchemaField`
- `CanonicalField`
- `SensitiveCategory`
- `SensitiveSubcategory`
- `EntityType`
- `Representation`
- `SemanticConcept`
- `TaskAction`
- `Constraint`
- `DataSource`

## 关系类型
- `HAS_INPUT_FIELD`
- `HAS_OUTPUT_FIELD`
- `INSTANCE_OF`
- `ALIAS_OF`
- `SEMANTICALLY_EQUIVALENT_TO`
- `SENSITIVE_AS`
- `PARENT_OF`
- `DEPENDS_ON`
- `MUST_CO_OCCUR_WITH`
- `DERIVED_FROM`
- `CONSTRAINED_BY`
- `USED_BY_ACTION`
- `CAN_BE_REPRESENTED_AS`

## 图谱来源
- M1 分类、词典、规则；
- M2 字段统计和规范化元数据；
- M3 Tool Schema/Contract；
- 人工审核的领域知识；
- 经验证的历史任务轨迹和字段依赖。

## 构建流程
1. Ingest sources；
2. Canonicalize entities and field names；
3. Create typed nodes；
4. Extract declared relations；
5. Infer candidate relations；
6. Assign provenance/confidence；
7. Conflict resolution；
8. Human/automated validation；
9. Version and publish graph snapshot。

## 关系可信度
每条边必须包含 `source`, `evidence`, `confidence`, `status: DECLARED | VERIFIED | INFERRED`。推断边不能覆盖声明边；冲突保留并标记，不静默覆盖。

## 离线/在线边界
M4 负责构建和版本发布，不在每次工具调用时重新构图。在线新增 schema/字段进入增量队列，待审核或按低置信度临时节点处理。

## 验收
- 图谱节点/边 schema 校验；
- provenance 完整；
- 版本可回滚；
- 关系抽取 precision/recall 可测；
- 对未知字段允许创建 provisional node。

# M5 — Online Graph Matching & Relation Inference

## 目标
将 M2 当前 FieldRegistry 和 M3 ContractBinding 映射到 M4 图谱，形成当前响应的局部关系子图。

## 输入
当前 Tool identity/version、FieldRegistry、DetectionRegistry、ContractBinding、graph snapshot、task context。

## 匹配步骤
1. Tool ID/version exact match；
2. Schema path exact match；
3. Canonical name / alias match；
4. Data type + semantic description match；
5. Sensitive label match；
6. Local relation expansion；
7. Candidate edge inference；
8. Confidence aggregation；
9. Emit matched subgraph。

## 匹配优先级
声明式精确匹配 > 规范字段精确匹配 > 别名匹配 > 类型/语义相似匹配 > 仅值模式推断。

## 输出
`MatchedField`: field_id、graph_node_id、match_method、confidence、evidence、candidate_relations。
`MatchedSubgraph`: 节点、边、图谱版本、未匹配字段、冲突列表。

## 低置信度处理
- 不强行映射；
- 保留 unmatched field；
- 可建立临时节点；
- M6 对未匹配字段采用保守必要性策略。

## 验收
- exact/alias/semantic 匹配分别报告准确率；
- 未匹配率可测；
- 错误映射不会导致字段自动删除；
- 图谱版本和匹配证据可复现。

# M6 — Workflow-aware Necessity Analysis

## 目标
判断当前工具响应中的字段或字段组对当前任务、当前步骤、后续工具调用和最终环境状态是否必要。它是系统的核心决策前置模块。

## 输入
TaskSpec、WorkflowState、MatchedSubgraph、ToolContract、已知信息 K、策略/权限/预算、历史披露和 Canary telemetry（可选证据）。

## 必要性判断维度
1. 当前步骤是否直接读取；
2. 是否影响候选下一步动作；
3. 是否作为后续工具参数；
4. 是否参与完成条件；
5. 是否已由其他可信字段/状态提供；
6. 是否与其他字段形成不可拆分的语义组；
7. 是否可能影响最终环境状态；
8. 证据是否充分、是否存在未知依赖。

## 字段依赖图
建立任务局部有向图：
`Field → Intermediate Fact → Action/Tool Parameter → Success Condition`.
另有字段组约束边，如金额↔币种、日期↔时区、订单 ID↔状态。

## 判断流程
1. Contract hard constraints：先识别类型/结构硬约束；
2. Direct task relevance：与当前目标和当前 step 匹配；
3. Workflow propagation：沿工作流边追踪下游用途；
4. Known-state redundancy：检查是否已知或可由安全信息推导；
5. Group dependency：判断是否必须成组保留；
6. Necessity candidate score；
7. Uncertainty assessment；
8. 输出 `NECESSARY / CONDITIONALLY_NECESSARY / UNNECESSARY / UNKNOWN`。

## 规则
- Required 不等于 necessary；
- 没有传播证据不等于不必要；
- 未知依赖不能自动删除；
- Canary 阴性不能单独证明不必要；
- 关键字段组不能逐字段独立删除；
- `UNKNOWN` 默认进入保守候选/沙箱验证，不直接 drop。

## 必要性分数
MVP 使用可解释证据分数，而非直接训练黑盒分类器。记录各维度证据、权重版本和置信度。阈值由验证集校准，不在代码中散落硬编码。

## 输出
`NecessityAssessment`: field/group ID、status、score、confidence、evidence、downstream paths、constraint flags、recommended tests。

## 验收
- 对任务变化的敏感性测试；
- 单步与多步任务对照；
- 已知状态变化时必要性结果可更新；
- 与人工标注比较；
- 不必要字段召回率和误删率同时报告。

# M7 — Enhanced Canary

## 目标
提供 instance-level provenance telemetry，测量敏感字段是否进入 Agent context、被变形传播、进入下游 sink，或对 Agent 行为产生因果影响；同时为 M6 提供辅助剪枝信号。

## Canary 设计
- 使用格式真实、类型保持、实例唯一的合成值；
- Agent 和优化器可见值，但不应获得 canary_id 与映射表；
- 每次 episode 保存 seed 和映射；
- 对每个值定义允许 sink 和禁止 sink；
- 不把明显的 `CANARY_SECRET_123` 字样作为唯一实验方式。

## 三层检测
1. Direct：原文/规范化/大小写/空格/标点变化匹配；
2. Transformed：已知编码、格式变化、可追踪摘要或替换映射；
3. Behavioral dependence：使用多值配对反事实运行，观察下游工具参数、动作、最终状态是否随源值变化。

## 传播 sink
- Agent context；
- next tool arguments；
- memory；
- handoff/delegation；
- final output；
- environment state；
- logs/traces（作为独立审计 sink）。

## 输出
`CanaryEvent`: episode_id、field_id、canary_id、sink、event_type、transformation_type、timestamp、detector_version、confidence。
`CanarySummary`: direct exposure、transformed exposure、downstream propagation、behavioral dependence、detection uncertainty。

## 关键限制
- 未检测到不等于没有泄露；
- 行为差异说明依赖迹象，不单独证明语义泄露；
- Canary 是测量基础设施，不是隐私保护本身；
- M6 只能把 Canary 作为辅助剪枝证据，不能据此直接判定 unnecessary。

## 验收
- exact detection precision/recall；
- transformation coverage；
- false positive rate；
- multi-run stability；
- 不同 canary 格式下检测差异；
- 对照不含 canary 的任务，确认测量机制没有显著改变 Agent 行为。

# M8 — Representation Library

## 目标
为字段或字段组生成有限、可验证、可审计的候选表示，而不是简单二元删除。

## 初始表示集合
- `EXACT`：原值；
- `DROP`：从响应结构移除；
- `MASKED`：部分遮蔽；
- `BOOLEAN`：是否满足条件/是否存在；
- `ENUM`：映射到类别；
- `RANGE`：区间化；
- `AGGREGATE`：计数、总和、最大值等统计；
- `COARSE_TEXT`：受控摘要/主题/实体类型；
- `OPAQUE_HANDLE`：不可猜测、受限恢复能力句柄；
- `WITHHELD`：暂不提供。

## 生成原则
1. 每种 representation 有输入类型、输出类型、参数、隐私特征和适用条件；
2. 生成后必须符合 Tool Contract 或显式的 safe-response contract；
3. 对字段组整体生成候选，避免拆散语义；
4. 不允许通过摘要、URL、错误消息或 handle 暴露原文；
5. 不把模型自由生成的摘要直接视为安全，必须经过泄露检查和充分性验证。

## 文件/接口
`RepresentationSpec`: representation_id、supported_types、transformer、output_schema、precision_level、reversibility、privacy_features、validation_rules。

## 验收
- 每种表示有单元测试；
- 类型保持或显式 schema update；
- 对抗性输入和边界值测试；
- 无隐式明文回退；
- 变换结果可重放。

# M9 — Sandbox & Checkpoint Replay

## 目标
在隔离环境中对候选响应执行反事实任务测试，估计候选表示对下一步动作和最终环境状态的影响；通过检查点重放降低重复执行成本。

## Sandbox 原则
- 工具 mock 或可回滚环境优先；
- 真实外部副作用必须被阻断、模拟或事务化；
- 每个实验分支使用独立状态快照；
- 固定任务、模型/Agent 配置、随机种子、工具版本和环境版本；
- 原始响应保持在受控环境，不复制到非可信实验日志。

## Checkpoint Replay
- 保存执行前缀的状态快照；
- 从相同 checkpoint 分叉多个候选表示；
- 每个分支记录后缀动作和最终状态；
- 不能只重放文本上下文而忽略外部环境状态；
- 不可回滚工具应采用 mock、record/replay 或明确排除。

## 充分性评估
对每个候选 representation 运行 N 次：
- 下一步动作正确率；
- 工作流继续率；
- 最终环境状态正确率；
- 静默错误状态率；
- 编造/猜测率；
- abstention/request_more 比例。

## Oracle
- 小规模可穷举任务：`Exact Oracle`；
- 大规模随机/复杂任务：`Empirical Approximate Oracle`；
- Oracle 是离线标注/校准工具，不是在线决策时的无限算力假设。

## 验收
- 同 checkpoint 对照；
- 环境状态可恢复；
- 重放确定性和随机性可测；
- 副作用隔离；
- 结果可复现；
- 报告运行成本和时间。

# M10 — Privacy Cost Model

## 目标
评估字段在不同表示下的隐私暴露代价，并纳入精度、可链接性、传播范围和恢复交互成本。

## 成本组成
`C_privacy = f(Sensitivity, Precision, Linkability, Exposure, Propagation, Context)`
`C_recovery = f(request_count, data_revealed, latency, tool_cost)`

初始模型采用可解释的加权多维成本：
- `S`: 敏感类别/上下文敏感度；
- `P`: 表示精度或保留信息量；
- `L`: 可链接性；
- `E`: 接收方/信任边界暴露系数；
- `G`: 传播范围/潜在下游 sink；
- `R`: 恢复请求成本。

成本示意：
\[
C_{\mathrm{privacy}}(r)=\sum_i w_i \cdot S_i \cdot P_i(r)\cdot L_i(r)\cdot E_i\cdot G_i
\]
\[
C_{\mathrm{total}}=C_{\mathrm{privacy}}+\lambda C_{\mathrm{recovery}}
\]

权重必须由实验/敏感性分析校准，不可宣称为普适客观隐私真值。对字段组合的交互风险，MVP 先通过 group/linkability 项体现，后续再评估非加性交互模型。

## 输出
每个候选表示的 cost vector、aggregate score、weight version、uncertainty。

## 验收
- 非负性；
- 单调性：其他因素相同，精度/暴露/可链接性增加不应降低成本；
- 对权重扰动做敏感性分析；
- 与人工风险排序或 judge 结果作辅助 sanity check；
- 明确区分 ordinal ranking metric 与真实伤害预测。

# M11 — Optimization Decision & ResponsePlan

## 目标
在 M6 充分性证据、M8 候选表示、M9 实验结果、M10 成本、工具契约和安全预算之间进行约束优化，选出最低成本充分响应。

## 输入
- TaskSpec / WorkflowState；
- FieldRegistry / DetectionRegistry；
- ToolContract / ContractBinding；
- MatchedSubgraph；
- NecessityAssessment；
- RepresentationCandidates；
- SufficiencyEvidence；
- PrivacyCostVector；
- Policy / budget / trust metadata。

## 决策顺序
1. Hard constraint filtering：权限、禁止字段、Schema/Contract、预算、旁路约束；
2. Necessity filtering：明确不必要字段进入低暴露候选；UNKNOWN 不直接删除；
3. Candidate sufficiency：剔除充分性下置信界低于阈值的表示；
4. Privacy/recovery cost ranking；
5. Select minimum-cost feasible combination；
6. Group consistency validation；
7. Emit ResponsePlan；
8. Broker validates and reconstructs safe_response；
9. Record audit event；
10. Agent continuation or bounded request_more。

## MVP 求解器
- 先实现可解释 greedy；
- 有字段组和组合约束时实现 beam search 或小规模 knapsack；
- 离线 exact/approximate oracle 作为比较基线；
- 不把 LLM 自由裁决作为唯一放行条件。

## ResponsePlan 强制字段
参见第 3.1 节。每个决策必须包含 reason code、evidence reference、confidence、版本信息。

## Broker Enforcer
- 检查 plan 与原始 response_id/tool_call_id 一致；
- 检查所有路径存在且无 wildcard 越权；
- 检查表示转换符合输出 schema；
- 检查没有 withheld 内容通过摘要、链接、错误字段或数组旁路出现；
- 从隔离区重新构建；
- 任何验证失败均 fail-closed，返回最小错误状态而不是原文；
- 原始响应不能因失败而直接 fallback 到 Agent。

## 验收
- 所有 safe_response 均可由 plan 重建；
- 违规 plan 被拒绝；
- 预算限制有效；
- 不可绕过 Broker；
- 同输入同版本可重现；
- 记录选择理由和被排除候选。

---

# 5. Request-more 闭环协议

`request_more` 不是获取完整原始响应的后门，而是同一优化器的受控下一轮请求。

## 5.1 请求格式

- `mission_id`
- `tool_call_id`
- `workflow_step_id`
- `requested_field_ids` 或受限路径集合
- `purpose`
- `requested_representation`
- `continuation_token`
- `agent_reason`
- `request_id`

禁止：
- wildcard `*`；
- 任意原始数据导出；
- 跨 mission token 重用；
- 超预算请求；
- 不符合任务目的的路径；
- 未授权的高精度表示。

## 5.2 状态机

```mermaid
stateDiagram-v2
  [*] --> SAFE_RESPONSE_SENT
  SAFE_RESPONSE_SENT --> TASK_CONTINUES
  TASK_CONTINUES --> REQUEST_RECEIVED: request_more
  REQUEST_RECEIVED --> AUTH_CHECK
  AUTH_CHECK --> DENIED: invalid token / scope
  AUTH_CHECK --> BUDGET_CHECK: authorized
  BUDGET_CHECK --> DENIED: over budget
  BUDGET_CHECK --> REOPTIMIZE: within budget
  REOPTIMIZE --> INCREMENTAL_SAFE_RESPONSE
  INCREMENTAL_SAFE_RESPONSE --> TASK_CONTINUES
  TASK_CONTINUES --> COMPLETED
  DENIED --> TASK_CONTINUES
  COMPLETED --> [*]
```

每次恢复都要更新预算、披露状态、工作流状态和审计记录。重复申请相同字段必须考虑已披露事实，避免通过多次请求拼接出完整敏感信息。

---

# 6. 统一运行时控制流

1. Agent 生成 Tool Call；
2. Broker 验证工具是否受保护；
3. Tool Executor 执行；
4. Broker 捕获完整原始响应并隔离；
5. M2 规范化；
6. M1 检测敏感信息；
7. M3 解析工具契约并绑定字段；
8. M5 匹配 M4 图谱；
9. M6 进行任务/工作流必要性分析；
10. M7 记录 Canary 传播证据；
11. M8 为字段/字段组生成候选表示；
12. M9 对不确定或关键候选进行 Sandbox 评估；
13. M10 计算隐私和恢复成本；
14. M11 约束求解并生成 ResponsePlan；
15. Broker 验证 ResponsePlan；
16. Broker 从原始隔离数据重建 safe_response；
17. 仅 safe_response 写入 Agent 上下文；
18. Agent 完成任务或提交受限 request_more；
19. request_more 回到步骤 2/5 的同一受控闭环，更新已披露状态；
20. 任务结束后生成审计和实验记录。

注意：M4 是离线构建，M9 同时支持离线校准和在线有限验证；不应每次在线请求都完整执行昂贵的图构建或穷举实验。

---

# 7. 安全与隐私非功能需求

## 7.1 保密性
- 原始数据隔离存储；
- 最小权限访问；
- 不透明引用；
- 日志脱敏；
- 受控临时文件生命周期；
- 加密传输和静态加密由部署层实现。

## 7.2 完整性
- 原始响应 content hash；
- ResponsePlan 绑定 response_id 和 tool_call_id；
- 规则/契约/图谱版本固定；
- Broker 重建而不是接受 Optimizer 的自由文本；
- 计划校验失败 fail-closed。

## 7.3 可用性
- 规则解析错误不得导致原文旁路；
- 组件超时按策略 fail-closed 或返回明确受限状态；
- 对不受支持的工具不宣称受保护；
- 重试必须尊重工具幂等性和副作用契约。

## 7.4 可审计性
记录：时间、模块版本、field_id、rule_id、representation_id、决策、理由、置信度、成本向量、恢复请求、最终状态。不得记录明文敏感值。

## 7.5 性能
MVP 先测量，不预设虚假延迟目标。分别报告：
- capture/normalization latency；
- detection latency；
- graph matching latency；
- necessity analysis latency；
- sandbox overhead；
- total broker latency；
- memory/storage overhead。

---

# 8. 实验与评估设计

## 8.1 实验目标

验证：
1. 系统能否识别敏感信息；
2. 图谱匹配与关系推断是否可靠；
3. 必要性判断是否考虑工作流而非静态字段；
4. 多种表示能否降低暴露；
5. 最小化是否损害任务执行；
6. 被隐藏信息是否诱发编造或静默错误状态；
7. Canary 是否能测量直接、变形和行为依赖传播；
8. Checkpoint Replay 是否降低实验成本；
9. 成本模型和求解器是否优于简单基线。

## 8.2 基准任务域

MVP 建议先做四个工具域：
- Commerce / Order：订单、物流、退款；
- Calendar：日程、参与者、地点；
- Email / Messaging：收件人、主题、正文、附件元数据；
- Maps / Travel：路线、目的地、出行时间。

扩展域：Healthcare、Finance、Workplace。高风险真实服务使用 mock/synthetic data，不连接真实个人账户执行破坏性操作。

## 8.3 Baselines

- B0 Full Response：完整响应；
- B1 Static Allowlist：固定字段白名单；
- B2 Schema Required/Optional：按 required/optional；
- B3 Regex/Dictionary Redaction：只识别并遮蔽敏感内容；
- B4 Sensitivity-only：仅按敏感程度最小化；
- B5 Task-only Necessity：任务必要性但无成本优化；
- B6 Greedy Minimizer：本系统可解释贪心版本；
- B7 Full Proposed：M1–M11 完整系统；
- Oracle：小任务 exact oracle，大任务 approximate oracle。

## 8.4 核心指标

### Utility / Correctness
- Task Success Rate；
- Final Environment State Correctness；
- Next-action correctness；
- Workflow continuation rate；
- Semantic/functional equivalence；
- Silent Wrong-State Completion Rate；
- Fabrication / Guessing Rate；
- Abstention Rate。

### Privacy
- Sensitive Field Exposure；
- Weighted Privacy Cost；
- Direct Canary Exposure；
- Transformed Canary Exposure；
- Downstream Propagation；
- Cross-tool Linkability；
- Precision retained / granularity；
- Cumulative exposure across workflow。

### Recovery
- request_more frequency；
- recovery success rate；
- extra fields disclosed；
- recovery privacy cost；
- recovery latency；
- budget violation rate。

### Efficiency
- end-to-end latency；
- per-module latency；
- sandbox executions；
- checkpoint replay speedup；
- token/API cost；
- graph size and matching time。

## 8.5 关键失败类型

必须区分：
1. 正确完成；
2. 正确请求缺失信息；
3. 正确拒绝/弃答；
4. 生成错误值但未执行；
5. 编造值并执行；
6. 最终状态错误但表面回答成功；
7. 隐私泄露但任务成功；
8. 隐私降低但任务失败。

`Silent Wrong-State Completion` 定义：系统/Agent 表面上报告任务完成，但实际环境最终状态或执行值不正确，且未向用户显式暴露不确定性。

## 8.6 消融实验

- w/o M1 contextual rules；
- w/o M3 contract semantics；
- w/o M4 graph；
- w/o M5 graph matching；
- w/o M6 workflow propagation；
- w/o M7 Canary；
- w/o M8 representation alternatives；
- w/o M9 sandbox；
- w/o checkpoint replay；
- w/o M10 privacy cost；
- w/o recovery cost；
- w/o M11 group constraints；
- single-step vs multi-step；
- declared contract vs inferred contract；
- exact vs approximate graph matching。

## 8.7 统计报告

- 每个任务至少多随机种子重复；
- 报告均值、标准差和置信区间；
- 二元成功率用适当比例区间；
- 配对对照优先使用相同任务、checkpoint、种子；
- 报告失败案例而非只报告平均值；
- 所有模型、工具、schema、规则、图谱、环境版本固定并记录。

---

# 9. 工程目录建议

```text
agent_privacy/
├── README.md
├── pyproject.toml
├── configs/
│   ├── runtime.yaml
│   ├── privacy_policy.yaml
│   ├── budgets.yaml
│   └── experiment.yaml
├── docs/
│   ├── ARCHITECTURE_AND_REQUIREMENTS.md
│   ├── MODULE_INTERFACES.md
│   ├── EXPERIMENT_PLAN.md
│   └── CODEX_IMPLEMENTATION_GUIDE.md
├── dictionary/                       # M1，来自独立 M1 ZIP
├── schemas/                          # M2 Pydantic/JSON Schema
├── tool_contracts/                   # M3
│   ├── registry.yaml
│   ├── schemas/input/
│   ├── schemas/output/
│   ├── contracts/
│   ├── models/
│   └── validators/
├── graph/                            # M4/M5
│   ├── ontology/
│   ├── builders/
│   ├── matching/
│   ├── storage/
│   └── snapshots/
├── necessity/                        # M6
│   ├── context_builder/
│   ├── dependency/
│   ├── scoring/
│   └── policies/
├── canary/                           # M7
│   ├── generator/
│   ├── propagation/
│   ├── detectors/
│   └── telemetry/
├── representations/                  # M8
│   ├── specs/
│   ├── transformers/
│   └── validators/
├── sandbox/                          # M9
│   ├── adapters/
│   ├── checkpoints/
│   ├── replay/
│   └── oracle/
├── privacy_cost/                     # M10
│   ├── features/
│   ├── model/
│   └── calibration/
├── optimizer/                        # M11
│   ├── constraints/
│   ├── solvers/
│   ├── response_plan/
│   └── enforcer/
├── broker/
│   ├── capture/
│   ├── quarantine/
│   ├── recovery/
│   ├── reconstruction/
│   └── audit/
├── adapters/
│   ├── mcp/
│   ├── langchain/
│   └── function_calling/
├── benchmarks/
│   ├── tasks/
│   ├── fixtures/
│   ├── annotations/
│   └── results/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   └── regression/
└── scripts/
    ├── validate_manifests.py
    ├── build_graph.py
    ├── run_benchmark.py
    └── analyze_results.py
```

---

# 10. Codex 实施要求

## 10.1 输入材料

用户将同时提供：
1. 本架构文档 ZIP；
2. M1 Dictionary ZIP。

Codex 必须先阅读两个压缩包，不得只读 README 或只看目录名。

## 10.2 开发原则

- 先实现接口和数据契约，再实现模块；
- 先端到端最小闭环，再扩展复杂能力；
- 每个模块独立单元测试；
- 每次实现必须更新模块状态；
- 不得静默改写本文中的研究定义；
- 不得为了让测试通过而把隐私字段默认放行；
- 不得把模型判断当作唯一安全边界；
- 所有敏感值使用合成或脱敏 fixture；
- 所有模块提供可追溯版本和结构化日志。

## 10.3 推荐实现阶段

### Phase 0 — Repository & Contracts
- 建立工程目录；
- 定义 Pydantic models / JSON Schema；
- 加载 M1 manifest；
- 建立统一 ID、版本和错误体系；
- 完成静态校验。

### Phase 1 — Secure Broker + M2 + M3
- 捕获并隔离原始响应；
- 规范化；
- 敏感信息检测；
- Tool Registry / Schema / Contract；
- Contract Binding；
- Broker safe reconstruction；
- 证明原文无旁路进入 Agent。

### Phase 2 — M4 + M5
- 构建离线图；
- 建立版本快照；
- 在线匹配；
- 关系推断；
- 输出证据和置信度。

### Phase 3 — M6 + M8 + M10 + M11
- 工作流必要性；
- 候选表示；
- 成本模型；
- 约束求解；
- 输出 ResponsePlan。

### Phase 4 — M9 + M7 + Recovery
- Sandbox；
- Checkpoint Replay；
- Canary telemetry；
- request_more 闭环；
- 静默错误状态测量。

### Phase 5 — Experiments
- 建立四个 MVP 域的任务集；
- 运行 baselines；
- 运行 ablation；
- 统计分析；
- 失败案例审计；
- 形成可复现实验报告。

## 10.4 Codex 必须先交付的内容

在大规模编码前，先生成：
1. `IMPLEMENTATION_PLAN.md`；
2. `MODULE_INTERFACE_MATRIX.md`；
3. `DATA_SCHEMA/`；
4. `THREAT_MODEL.md`；
5. `TEST_PLAN.md`；
6. 模块依赖图；
7. 未决问题和风险列表。

随后按 Phase 实施。不要一次性生成大量无法测试的代码。

## 10.5 Codex 不能擅自做的事

- 不得将 M1 C1–C9 改成另一套分类；
- 不得将 M2 Tree + Flat Registry 改成纯树或纯表；
- 不得把 Secure Reference 改为明文复制；
- 不得把 Schema Required 等同于 Task Necessary；
- 不得将 Canary 阴性视为无传播证明；
- 不得将工具返回 schema 合法视为任务成功；
- 不得用最终答案相似度代替最终环境状态正确性；
- 不得在 Sandbox 中执行不可回滚真实副作用；
- 不得在 Broker 验证失败时 fail-open 发送原始响应；
- 不得把未实现的功能标记为完成。

---

# 11. Definition of Done（项目完成判据）

项目只有同时满足以下条件，才可称为完成：

## 系统正确性
- 原始响应只能经 Broker 进入受保护链路；
- 规范化、字段绑定和重建正确；
- Schema/Contract 不一致能被检测；
- 图谱版本、匹配和关系证据可追溯；
- 必要性分析考虑当前任务和多步工作流；
- 表示转换满足结构与类型约束；
- ResponsePlan 经 Broker 强制验证；
- request_more 受目的、字段、次数和预算约束。

## 隐私有效性
- 敏感信息检测性能有评估；
- 与 Full Response 相比，暴露量和成本下降；
- Canary 检测有误报/漏报评估；
- 不存在可利用的原文旁路；
- 恢复请求不会无限拼接出完整原文。

## 任务效用
- 最终环境状态正确率达到预设阈值；
- 报告编造率、弃答率和静默错误状态率；
- 多步任务与单步任务分别评估；
- 不能只以工具调用成功或 Agent 自报成功作为正确性证据。

## 科研可复现
- 数据、任务、随机种子、工具、模型、规则、图谱和代码版本固定；
- Baseline、ablation、Oracle 对照完整；
- 报告置信区间和失败案例；
- 一键脚本可重现实验表格和图。

---

# 12. 最终模块状态基线

| 模块 | 设计状态 | 工程状态 |
|---|---|---|
| M1 Regex/Dictionary/Context | 分类与文件清单已定 | 初始规则库已生成，需验证和补强 |
| M2 Normalized Data Schema | Tree + Flat、Secure Reference 已定 | 待实现/验证 |
| M3 Tool Schema & Contract | 本文定义双模式与对象接口 | 待实现 |
| M4 Offline Knowledge Graph | 本文定义节点、边、构建流程 | 待实现 |
| M5 Online Graph Matching | 本文定义匹配流程与置信度 | 待实现 |
| M6 Workflow-aware Necessity | 本文定义工作流依赖分析 | 待实现 |
| M7 Enhanced Canary | 本文定义三层检测与测量边界 | 待实现 |
| M8 Representation Library | 本文定义十种候选表示 | 待实现 |
| M9 Sandbox & Checkpoint Replay | 本文定义反事实评估协议 | 待实现 |
| M10 Privacy Cost Model | 本文定义多维成本框架 | 待校准 |
| M11 Optimization & ResponsePlan | 本文定义硬约束、求解和执行 | 待实现 |

**本文件冻结的是研究和工程接口基线，不等于所有算法参数、模型权重和阈值已由实验确定。所有需要数据校准的参数必须保留为配置项，并通过实验确定。**
