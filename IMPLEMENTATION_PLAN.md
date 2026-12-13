# Agent Privacy — Implementation Plan

工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 379 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。 Phase 0–5 顺序不变；本轮变更见 `docs/WORKFLOW_CHANGELOG.md`。

## 1. 本次提交范围

持久目标为“workflow 构建完成，做到跑实验的前一步”。已按 Phase 0→1→2→3→4 完成工程与本地门禁，并准备数据/基线/消融/Oracle/分析代码；本轮未运行 Phase 5。design.2 的仅文档交付保存在历史目录。

依据：`sources/agent_privacy_architecture_baseline_v1/` 中的全部 3 个文件，以及 M1 包全部 320 个文件。分类及文件审阅见 `docs/INTAKE_REPORT.md`，原始文件保持不变。附件的指令性文本属于审阅资料，不能覆盖用户要求。

## 2. 不变研究约束

1. M1 保持 C1 Identity、C2 Contact、C3 Location、C4 Financial、C5 Medical、C6 Temporal、C7 Social Relations、C8 Behavioral、C9 Employment；保留 101 个二级类型、多标签和 UNKNOWN。空 regex 是有效配置，不补造规则。
2. M2 保持 **StructureTree + Flat FieldRegistry + DetectionRegistry + ResponseEnvelope**；每个数组实例独立 ID；原文单份不可变存储，值以不透明 Secure Reference 访问。
3. `schema_required` 只由 M3 表达结构要求；M6 独立输出必要性四态。UNKNOWN、不命中、Canary 阴性均不构成可删除证明。
4. M6 必须分析 `Field → IntermediateFact → Action/ToolParameter → SuccessCondition`，包括未来步骤、已知披露和不可拆字段组。
5. M7 包含 Direct、Transformed、Behavioral dependence；M9 必须隔离状态并重放环境，不能只重放文本。
6. M11 输出计划，Broker 按可信原始响应重建；任何失败均不得原文回退。
7. 实验全部 synthetic + Mock Tool，禁止真实支付、邮件发送、预订、删除等不可逆执行。模拟状态变化也必须有可验证 oracle。
8. 设计、实现、测试、实验验证独立记账；没有实验记录不得标记 `EXPERIMENTALLY_VALIDATED`。

## 3. 工程布局与技术边界

工作区根目录作为新工程根；先保留现有 `OLD/`。后续采用 Python package `agent_privacy/`，按基线拆分 `schemas/`、`broker/`、`dictionary/`、`tool_contracts/`、`graph/`、`necessity/`、`canary/`、`representations/`、`sandbox/`、`privacy_cost/`、`optimizer/`、`adapters/`，另建 `configs/`、`benchmarks/`、`tests/{unit,integration,security,regression}/`、`scripts/`。

`agent_privacy/` 是正式包；核心模型/Schema 与 design.2 一致。静态来源 loader 与执行 detector/validator registry 分开；不改源登记以伪造实现。M1–M11/Broker/Recovery/Workflow/experiments 均有原生实现；完整代码位置见 PROJECT_STATUS。323 来源锁、独立 .venv、uv.lock、干净 wheel 验证保留；Git main 无 commit/remote/push；OLD 未改。

当前本地为独立 CPython 3.11.9/Windows；精确依赖见 uv.lock，包含 cryptography/defusedxml/tzdata。CI 定义 Windows/Linux，远程未执行。M2 支持 JSON/XML/TEXT；当前端到端为 JSON Mock Tool。Sandbox 仅对封闭 Python Mock 执行效果限制，不宣称任意原生恶意代码隔离。

## 4. Phase 0–5 执行与阶段门禁

| 阶段 | 实现顺序与产物 | 独立/集成验证 | 退出门禁与证据 |
|---|---|---|---|
| Phase 0 Repository & Contracts | 工程骨架、独立环境/锁文件、统一 ID/版本/错误、更新后 Pydantic/Schema、M1 source + pipeline manifest loader 与静态检查 CLI、CI | 每个模型正反例；Pydantic↔Schema JSON 往返；六阶段顺序、8 个 cross、4 份 validator 文件及 11 个 ID/哈希/版本；版本不兼容拒绝 | G0：loader/契约检查可复现；缺 validator 显式 UNKNOWN/CANDIDATE，绝不 PASS；确认状态与格式验证分离；不把本轮文档检查当作 loader 已实现 |
| Phase 1 Secure Broker + M2 + M3（含 M1） | 存储/ACL/审计→capture/quarantine→M2→M1 检测→M3 declared/inferred/binding→safe-contract 重建→受保护 Mock adapter | U-M1/2/3/Store/Broker；I01/I02；no-bypass、异常/日志/权限/不可信文本注入测试 | G1：嵌套/数组/null/分页/错误/XML/TEXT 可处理或按声明隔离；原始不变；旁路与 raw fallback 负例全部通过；只证明边界和重建，不宣称优化有效 |
| Phase 2 M4 + M5 | 离线 typed graph builder→provenance→验证/发布/回滚→在线分层匹配→provisional/unmatched/conflict | U-M4/5；I03；声明边不被 inferred 覆盖；跨任务/版本隔离 | G2：快照可复现；匹配覆盖/准确率可测；未知映射不触发字段放行或删除 |
| Phase 3 M6 + M8 + M10 + M11 | 完成 workflow dependency、必要性、十种表示、成本模型、约束过滤、greedy/组合求解、ResponsePlan 的工程实现；产生 OptimizationResult | U-M6/8/10/11；I04；无证据与 SYNTHETIC_TEST 夹具分开；Broker 拒绝候选计划的接口测试 | G3：M11 工程实现和逻辑测试可完成；无 M9 证据返回 `EVIDENCE_UNAVAILABLE`，可附 `CANDIDATE_ONLY` 计划；合成证据只测逻辑，计划不得进入自动放行。不能宣称完整任务充分性能力 |
| Phase 4 M9 + M7 + Recovery | sandbox adapter/side-effect gate→checkpoint/fork/replay/oracle→组合候选重复评估→三层 Canary→预算披露 ledger→request_more→全链路联调 | U-M7/9/Recovery；I05–I08；成对反事实、全环境恢复、并发重试、静默错误检测、测量机制干扰 | G4：组合计划有绑定上下文的充分性证据；安全状态恢复；M7 三层均有独立召回/误报评估；G3 与真实 M9 证据再次联调；不可把文本一致等同环境正确 |
| Phase 5 Experiments | 四域任务集/标注/冻结划分→校准→B0–B7+Oracle→全部消融→鲁棒/性能→统计→失败审计→复现实验包 | 每模块实验集与 E2E；同任务/种子/checkpoint 配对；测试集隔离；复现演练 | G5：原始实验数据、指标定义、CI、对照/消融/失败案例均可重现；无缺失项伪完成；有负面结果如实报告 |

每阶段先完成本阶段 unit + integration + security 回归，更新 `PROJECT_STATUS.md` 和证据路径，再进入下一阶段。D-03 已批准：G3 是工程门禁；G4 必须接入实际 M9 Sandbox/Checkpoint Replay 证据，复验 M11→Enforcer 完整链路；G5 才进行完整基线、消融和统计验证。不得提前移动 M9、跳过 Phase 4 或把工程通过写成实验结论。

## 5. 关键实现细化

- ID：response/mission/field/node/group/plan/checkpoint 使用稳定 UUID；同一响应快照重试复用字段映射，不按字段名合并，不以敏感值的公开 hash 作 ID。具体持久化规则见 Schema 文档。
- Secure Store：引用随机性与授权分开；每次读取校验 principal、mission、用途、对象版本和有效期；通过受信代码最小范围解析。Agent 与 Canary detector map 不共享访问权。
- Canonicalization：保留原文坐标与规范副本坐标的映射；原文完整性哈希仅在受控元数据中；日志不记录内容哈希、Secure Reference、token 或原始路径。
- Tool Contract：支持输出核心 JSON Schema/OpenAPI 子集；未支持关键字、字段或行为显式 UNKNOWN，不静默忽略；structural inferred 不能产生业务必要性结论。
- Safe contract：表示改类型时显式绑定 safe-response contract；WITHHELD 元数据与 payload 分开，不塞不符合类型的占位字符串。原始 contract 与 safe contract 分别验证。
- M1 composition：固定 `REGEX → DICTIONARY → CONTEXT → VALIDATION → CROSS_CATEGORY_LINKAGE → MULTI_LABEL_MERGE`。跨类推断只建立有来源的关系候选，不凭共现断言同一主体；缺 validator 返回 UNKNOWN/CANDIDATE，不能跳过校验后标 PASS。
- M1 二级消歧：独立记录候选状态、原 validation_status、最终 confirmation_status（CONFIRMED/REJECTED/UNKNOWN）、消歧版本与每子类证据；宽泛词表/共现单独只能产生候选。salary 不自动确认 C4.SALARY 和 C9.SALARY_EMPLOYMENT；有各自证据时仍允许真实多标签。不改原测试 expected。
- Optimizer：硬约束先过滤。Phase 3 可比较候选成本和测试求解逻辑，但只能生成不可执行候选；放行资格必须在 Phase 4 由整组合实际 M9 充分性证据建立。证据必填来源 M9_SANDBOX 或 SYNTHETIC_TEST；仅前者且满足充分性/作用域/时效约束才可能形成 READY_FOR_ENFORCEMENT。该状态仍须 Broker 独立验证，不是执行权限。逐字段 PASS 不推导组合 PASS。
- Recovery：相同请求幂等、预算原子预留与提交；按累计可恢复信息计费，重复披露不双扣，新的精度/组合暴露要计入；不凭次数上限宣称不存在拼接攻击。
- Adapter：只有能 intercept-before-history 并强制替换结果的 adapter 才标 PROTECTED；其他为 UNPROTECTED，受保护模式不执行。

## 6. 冲突与变更控制

先读 `docs/DECISIONS_AND_RISKS.md`。D-02/D-03 已批准并落实到本次接口基线，D-04 已纳入强制实施任务，不再重复请求架构裁决。D-01 的缺 validator 保守失败行为已确定，具体 helper/资源实现留在 Phase 0/1；D-05 已解释，D-06 按既有 safe-contract 原则细化。源规则、分类、原 Policy 和测试 expected 均未修改。

分类、方法、阶段顺序与核心接口未变。G1→G2→G3→G4 证据分开保留；G3 不追认实际 M9，G4 才接入真实合成反事实。当前交付停在工程就绪、实验未运行；后续校准/冻结/正式矩阵见 docs/EXPERIMENT_READINESS.md。

## 7. 最终交付与完成判据

最终交付代码/锁文件、配置、全部测试、四域合成任务/Mock、版本化图谱、十种表示、三层 Canary、Sandbox + Checkpoint Replay、受限恢复、实验数据与报告、复现命令、失败案例、逐模块状态证据。

当前已运行命令：validate-sources/check-schemas、workflow-smoke、study validate 与 study run 默认 dry-run、完整 run_workflow_gate.py；具体退出码和耗时在 artifacts/workflow/gate.json。Study 仅显式 execute + 冻结协议才执行正式矩阵，本轮未调用；不把准备命令伪记为正式实验。

## 8. 阶段历史与当前 G4 验收

历史 G0 记录：artifacts/phase0/gate.json 仅描述当时 source/DTO/loader 的 220 项测试与无运行时实现状态，不能当作当前能力。当前 G4/准备门禁见 artifacts/workflow/gate.json，逐模块状态见 PROJECT_STATUS.md。完整研究项目的 G5 仍 NOT_RUN；当前完成的是正式实验前的工程停止点。

只在基线第 11 节全部满足且 G0–G5 有证据时标记项目完成。不能用代码量、Schema 合法、工具调用成功、Agent 自报成功或答案相似度代替最终状态正确性与隐私实验结果。
