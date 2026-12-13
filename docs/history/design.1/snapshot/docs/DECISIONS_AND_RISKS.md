# 冲突报告、待决事项与风险

状态：`OPEN_FOR_REVIEW`；日期：2026-11-17。以下建议均未修改源 ZIP，未自动视为研究方法变更获批。

## 1. 发现与待决处理

| ID / 分类 | 来源与事实 | 影响 | 提议处理（未实施） | 受影响门禁 |
|---|---|---|---|---|
| D-01 / 定义缺口 | M1 `regex_patterns/identity/cn_id_card.yaml` 引用 `valid_calendar_date`；`temporal/date.yaml` 引用 `calendar_date_parse`；`financial/iban.yaml` 引用 `iban_country_length`；4 个 validator 文件仅定义其他 8 个 ID | loader 不具备完整 validator resolution；不能把缺实现视作验证成功 | 外部版本化 implementation registry 补齐这 3 个名字，记录与包内说明的对应；不改 M1 文件/ID。未补齐前受影响检测保留 UNKNOWN/CANDIDATE，不产生 VALIDATED_FORMAT。是否合并两个日期 helper 只在 implementation 内建 alias 且有回归证据 | G0 resolution；G1 检测 |
| D-02 / pipeline 差异 | 架构 M1 流程：REGEX→DICTIONARY→CONTEXT→VALIDATION→CROSS_CATEGORY；包内 `DETECTION_POLICY.yaml`：末步是 MULTI_LABEL_MERGE，无显式 cross；manifest 仅注册 303 个二级文件，无 cross/validators 路径字段 | 若只按 policy/manifest 执行会漏掉 8 个 cross 规则，或产生未声明加载次序 | 提交显式 composition：REGEX→DICTIONARY→CONTEXT→VALIDATION→CROSS_CATEGORY_LINKAGE→MULTI_LABEL_MERGE；通过独立只读 auxiliary manifest 列出 cross/validator hash。需确认后再实施，不覆写源 policy | G0/G1 |
| D-03 / 阶段依赖冲突 | 架构 M11 需要 M9 的充分性证据并过滤 LCB；推荐阶段却先 Phase 3 M11、后 Phase 4 M9 | 若 Phase 3 宣称完整可自动放行，会凭空补证据或跳过约束 | 保持 Phase 0–5 顺序，Phase 3 只完成接口/求解器/人工合成测试夹具；无 M9 证据 `EVIDENCE_UNAVAILABLE`；Phase 4 后补真实证据并复验 G3。备选是移动 M9 核心到 Phase 3，但那属于阶段偏差，未采用 | G3 是组件门禁而非充分性完成；G4 才端到端 |
| D-04 / 语义粒度缺口 | 例如 medical 的 12 份非空词表完全相同，financial 10 份、social_relations 10 份、employment 12 份分别共用词表；同一类别 context 模板也相同 | 不可因命中通用词便给所有二级类型同时确认；现有 6 个测试无详尽 span/拒绝标签定义；T004 “I was diagnosed…” 的英语语义未由现有模板完整定义 | 保留原规则作为候选证据；新增版本化 disambiguation 实现/标注规范、弱候选与确认标签分开；原规则增补如需改词项须先提变更；不得为了通过 6 例而删改 expected | G1 标签确认及 Phase 5 检测实验 |
| D-05 / 计数口径 | BUILD_SUMMARY.total_files=319；实际 ZIP=320，dictionary/ 内恰为 319 个文件，另有根 BUILD_SUMMARY.json | 不是漏解压，不能报 319/320 完成 | 记录为统计作用域差异，不改源 summary；交付按 ZIP 320/320 计 | 无阻断 |
| D-06 / safe schema 细化 | 架构允许 BOOLEAN/RANGE 等改变原字段类型，同时要求合法输出；基线明确允许显式 safe-response contract，但未给 wire shape | 不能把 WITHHELD 字符串填进数值字段，也不能盲目套原 schema | 提出 SafeResponse envelope + 独立 safe contract，缺失项元数据离开 payload；保持 source_map 在 Broker 内部。属于接口细化草案，Phase 0 冻结 | G0/G1/G3 |

D-01–D-04 影响语义实现，需先形成明确决策；它们不阻止本轮设计交付。D-05 是已解释的计数差异。D-06 是基线许可范围内的接口细化提案，不擅自放宽约束。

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

每条决策记录 `decision_id / source_refs / alternatives / selected_option / rationale / research_claim_impact / schema_migration / data_migration / regression_tests / decision_owner / decided_at / status`。未决项不得填伪造批准者或日期。当前没有偏差被执行。
