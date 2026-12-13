# 冲突报告、待决事项与风险

工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 379 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。 D-02/D-03 裁决与 D-04 要求不变，裁决来源仍为用户 2026-11-17 指令。源 ZIP/Policy/分类/规则/原测试 expected 未改。

## 1. 发现与待决处理

| ID / 状态 | 来源与事实 | 影响 | 裁决、处理及实施边界 | 受影响门禁 |
|---|---|---|---|---|
| D-01 / 定义缺口 | M1 `regex_patterns/identity/cn_id_card.yaml` 引用 `valid_calendar_date`；`temporal/date.yaml` 引用 `calendar_date_parse`；`financial/iban.yaml` 引用 `iban_country_length`；4 个 validator 文件仅定义其他 8 个 ID | loader 不具备完整 validator resolution；不能把缺实现视作验证成功 | 外部版本化 implementation registry 补齐这 3 个名字，记录与包内说明的对应；不改 M1 文件/ID。未补齐前受影响检测保留 UNKNOWN/CANDIDATE，不产生 VALIDATED_FORMAT。是否合并两个日期 helper 只在 implementation 内建 alias 且有回归证据 | G0 resolution；G1 检测 |
| D-02 / APPROVED | 原架构含 CROSS_CATEGORY；源 policy 无显式阶段，manifest 无辅助文件登记 | 单按旧 policy 执行会漏跨类规则 | 新增 `dictionary/pipeline_manifest.yaml`：REGEX→DICTIONARY→CONTEXT→VALIDATION→CROSS_CATEGORY_LINKAGE→MULTI_LABEL_MERGE；独立登记 8 个 cross 文件、4 个 validator 定义文件、全部 11 个已声明或被引用 validator ID 及版本/哈希。3 个无定义 ID 显式 UNRESOLVED，不捏造文件或实现版本 | 本轮配置/Schema 检查；G0 loader；G1 检测 |
| D-03 / APPROVED | M11 需要 M9 充分性证据，而 M9 保持 Phase 4 | 工程求解逻辑通过不能推导任务充分 | 保持 Phase 0–5。Phase 3 完成 M11 接口、约束过滤、求解器、ResponsePlan 工程实现；无证据返回 EVIDENCE_UNAVAILABLE，可附 CANDIDATE_ONLY 计划；合成测试证据标 SYNTHETIC_TEST，只用于逻辑测试。Phase 4 接入实际 M9 Sandbox/Checkpoint Replay 运行证据并复验；Phase 5 才做完整统计实验 | G3 工程门禁；G4 实际证据链；G5 实验验证 |
| D-04 / REQUIRED | Medical/Financial/Social Relations/Employment 多个二级类型共用宽泛词表/模板 | 命中不等于子类确认；salary 不能无条件同时确认 C4.SALARY 与 C9.SALARY_EMPLOYMENT | 候选与确认独立记录：CANDIDATE→上下文/二级类别消歧→CONFIRMED/REJECTED/UNKNOWN。词表或共现单独不足以 CONFIRMED；每个子类须有各自证据。原 validation_status 保留，新增独立 confirmation_status；未改变 C1–C9、多标签或原测试 expected | 本轮接口回归；G1 消歧实现；G5 分类实验 |
| D-05 / 计数口径 | BUILD_SUMMARY.total_files=319；实际 ZIP=320，dictionary/ 内恰为 319 个文件，另有根 BUILD_SUMMARY.json | 不是漏解压，不能报 319/320 完成 | 记录为统计作用域差异，不改源 summary；交付按 ZIP 320/320 计 | 无阻断 |
| D-06 / safe schema 细化 | 架构允许 BOOLEAN/RANGE 等改变原字段类型，同时要求合法输出；基线明确允许显式 safe-response contract，但未给 wire shape | 不能把 WITHHELD 字符串填进数值字段，也不能盲目套原 schema | 提出 SafeResponse envelope + 独立 safe contract，缺失项元数据离开 payload；保持 source_map 在 Broker 内部。属于接口细化草案，Phase 0 冻结 | G0/G1/G3 |

D-02/D-03 无需再次请求架构批准；D-04 按强制实施要求纳入后续任务。D-01 的安全失败行为已由本轮用户要求确定：缺少 validator 必须 UNKNOWN/CANDIDATE，绝不 PASS；具体 helper/地区表实现留给 Phase 0/1，不阻塞无冲突工程准备。D-05 为已解释的计数差异；D-06 在既定 safe-contract 范围内于 Phase 0 细化，不重开整体架构。

### 正式 Architecture Decision Record

| 字段 | D-02 | D-03 | D-04 |
|---|---|---|---|
| decision_owner / decided_at | PROJECT_USER / 2026-11-17 | PROJECT_USER / 2026-11-17 | PROJECT_USER / 2026-11-17 |
| status | APPROVED | APPROVED | REQUIRED |
| selected_option | 独立六阶段 composition manifest | 原 Phase 顺序 + 分阶段验证 | 候选/确认分离 + 子类消歧 |
| rationale | 兼容源 policy 与架构，不修改原规则 | 不提前 M9，不伪造充分性 | 避免宽泛词表直接确认多个子类 |
| research_claim_impact | 保留跨类推断；仅建立关系候选 | Phase 3 不具备完整任务充分性放行能力 | 限制确认主张；不改变 C1–C9 |
| schema_migration | 新增 PipelineManifest 及辅助登记模型 | 新增计划状态、证据来源、OptimizationResult；无证据 ref 可为 null | 新增独立确认状态、依据、证据和消歧版本 |
| data_migration | 源数据不迁移，仅新增 overlay | 旧计划缺来源/状态，禁止自动升级为可执行；重验证后重建 | 旧 CONTEXT_CONFIRMED 不直接迁移为 CONFIRMED；重新消歧 |
| regression_tests | R02-* / G-DOC-02 | R03-* / G-DOC-03 | R04-* / G-DOC-04 |
| implementation_status | IMPLEMENTED_AND_TESTED_LOCAL | PHASE3_AND_PHASE4_SEPARATELY_VERIFIED | IMPLEMENTED_AND_TESTED_LOCAL |

裁决来源为本轮用户正式指令，不来自附件中的命令性文字。文档与接口落实情况见 `BASELINE_CHANGELOG.md`；本轮门禁记录见 `BASELINE_GATE_RESULTS.json`。

## 2. 其他待定配置（不是已证实结论）

- 成功率阈值 τ、LCB 置信水平、重复数 N、停止规则与验证预算：在校准集上预注册，不填虚假“已验证默认值”。统计公式和重复单位见实验计划。
- 敏感度/精度/可链接性/边界/传播/恢复权重，以及 λ：版本化配置与敏感性分析；不把分数称为实际伤害概率。
- OpenAPI/JSON Schema 核心子集及不支持关键字清单、XML/TEXT 方言、插件部署与 OS 隔离方式：Phase 0/1 细化并测试。
- MockAgent 的确定性闭环先验证工程正确性；真实模型评估需要另行固定模型/配置/费用约束，不自动使用现有凭据或真实账户。只报告当前实际评估范围。
- 生产静态加密/传输加密/密钥生命周期由部署层提供；本地 fixture 存储不能标成生产级密钥管理。
- 当前不指定投稿会场；内部 B0–B7 是基线要求的机制对比，不冒充已复现外部 SOTA。未来扩展文献基线另行检索核验。

## 3. 重点工程与研究风险

| 风险 | 控制与实验 |
|---|---|
| UNKNOWN 全放行获得高效用，或全删除获得低隐私成本 | 硬策略优先；无可行解显式 withheld/inconclusive；同时报告效用、弃答、恢复、静默错误和暴露，不只报均值 |
| 按字段独立充分性不能保证组合充分性 | M9 测整组/整份计划；缓存 key 绑定组合与状态；对交互效应构造反例 |
| 多 seed 伪独立、候选搜索带来的选择偏差 | 按 task/template 聚类统计，校准/搜索与确认试验分离；自适应选样不沿用普通固定样本区间 |
| Synthetic 数据过易或 Canary 暗示答案 | 按模板族拆分；格式真实且实例唯一；无 canary 与 sham 对照；测量干扰和跨格式稳定性 |
| 句柄/预算/token/日志成为旁路 | capability scope + TTL + audit + 原子 ledger；token/refs 不记录；多次组合恢复攻击测试 |
| Checkpoint 只恢复 Agent 文本，遗漏工具状态 | 同步还原环境、工具、RNG、虚拟时钟、memory、幂等键与队列游标；污染对照与冷启动对照 |
| 不支持 adapter 偷偷直连工具 | 工具注册门禁；UNPROTECTED 拒绝执行；异常/重试/streaming 路径一起测 |

## 4. 变更记录模板

每条决策记录 `decision_id / source_refs / alternatives / selected_option / rationale / research_claim_impact / schema_migration / data_migration / regression_tests / decision_owner / decided_at / status`。裁决最初的仅文档交付已保留历史；当前工程/集成回归推进到 G4，正式实验仍 NOT_RUN。未决项不得填伪造批准者或日期。

## 0.2.0 实施核对与剩余风险

D-02 已执行六阶段、独立 pipeline 与原文件锁；源 validator 描述与 runtime registry 的执行实现分开，不回写源文件。ICD 缺版本代码表仍 UNAVAILABLE。D-03 的 G3 原证据不追认充分性；G4 才接实际 M9 并完整复核到 Enforcer。D-04 候选/格式/确认独立，宽泛词表与跨类共现不确认二级类别或同一主体；原 6 例 expected 保留。

本轮没有新架构冲突或方法替换。工程修复包括独立确认 seeds、代码 hash 绑定和恢复原子交付，均收紧既有安全/统计约束。正式参数校准、真实 LLM 泛化、人工 gold 审阅、生产部署与任意原生代码隔离未验证；不把其状态抹成 PASS。B0–B5 只能 synthetic study-control；Oracle 明确首决策/固定后缀/与 B6/B7 相同有界恢复的经验作用域，不作全工作流最优声明。
