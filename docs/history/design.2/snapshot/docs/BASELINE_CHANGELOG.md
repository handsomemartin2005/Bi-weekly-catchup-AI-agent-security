# 接口基线变更清单与迁移说明

变更号：`BASELINE-20261117-02`；原版本 `1.0.0-design.1` → 新版本 `1.0.0-design.2`；日期 2026-11-17。裁决来源为本轮用户正式指令，decision_owner=PROJECT_USER。D-02/D-03 为 APPROVED，D-04 为 REQUIRED；本轮只落实文档、接口与组合配置，不启动运行时模块编码。

## 1. 逐项变更、原因、影响与回归

| 文件/范围 | 原因与实际更新 | 接口/研究影响 | 回归检查 |
|---|---|---|---|
| `docs/DECISIONS_AND_RISKS.md` | 正式记录 D-02/D-03 批准和 D-04 强制要求；区分 D-01 尚待实现与安全失败语义已定 | 不再把已批准项目列为待裁决；不改研究方向 | G-DOC-06 / ADR 状态检查 |
| `IMPLEMENTATION_PLAN.md` | 固定六阶段组合；Phase 3 工程、Phase 4 实际证据、Phase 5 实验分别定义；补消歧任务 | M9 不提前；M11 工程完成不等于具备完整充分性放行能力 | R02-* / R03-05 / G-DOC-06 |
| `MODULE_INTERFACE_MATRIX.md` | M1 接收 PipelineManifest；DetectionRecord 分离最终确认；M11 返回 ModuleResult[OptimizationResult]；补候选拒绝和来源核验 | 无证据 EVIDENCE_UNAVAILABLE，合成证据 SYNTHETIC_TEST_ONLY；两者仅候选，不能送执行 | R03-* / R04-* |
| `docs/ARCHITECTURE.md` | 依赖图补实际证据门禁/候选终点；说明六阶段和确认边界 | 保持 M1–M11 拓扑与信任边界；候选不产生 receipt/token/披露预算提交 | G-DOC-03 / R03-05 |
| `dictionary/pipeline_manifest.yaml`（新增） | 独立 overlay，登记顺序、8 cross、4 validator 文件、11 ID 的定义/实现版本及哈希 | 原 Policy/manifest/规则无修改；3 缺定义 ID 显式 UNRESOLVED，所有实现版本为 null | R02-01…05；4 项来源篡改反例 |
| `dictionary/README.md`（新增） | 明确 source_root 相对解析、只读源、版本继承、尚无 loader | 文件无内置 version 时如实为 null；不伪造代码实现/校验 PASS | G-DOC-02 / G-DOC-07 |
| `DATA_SCHEMA/PYDANTIC_MODELS.md` | 新增 6 个 pipeline 登记模型及 OptimizationResult；扩展检测、证据、计划和 ModuleResult；给出条件约束 | 82 个基础模型；候选/确认与候选/可送验证计划分开；无证据 ref 可为 null | 全模型往返；47 项拒绝反例；11 项正向回归 |
| `DATA_SCHEMA/agent_privacy.schema.json` | 从自编蓝图重导出；七类根入口；增加可导出的计划/确认条件 | 缺来源/合成证据计划不能符合 READY 的形状；动态来源真实性仍由运行时核验 | G-DOC-03/04/05；JSON Schema 与 Pydantic 分层记录 |
| `DATA_SCHEMA/README.md` | 记录新字段、版本迁移、M11 状态表和模型责任 | 明确旧 CONTEXT_CONFIRMED 不直接确认、旧计划不得自动升级 | G-DOC-06 |
| `DATA_SCHEMA/examples/` | 更新五份原示例；新增 PipelineManifest、OptimizationResult、ResponsePlanSyntheticTestOnly、DetectionCandidateUnknown；更新说明 | 全为设计形状示例；所有持久化 M11 示例不可执行；不是实验数据 | 各模型/根入口校验；示例只读重建比对 |
| `TEST_PLAN.md` | 新增 R02/R03/R04 回归规格，区分本轮接口检查与未来模块测试 | 所有实际 detector/Enforcer/solver/Sandbox 测试保持 NOT_RUN | G-DOC-07；原 6 例 expected/hash 不变 |
| `PROJECT_STATUS.md` | 更新批准状态与文档里程碑；M11 增加工程/实际证据/完整链路/实验分层状态 | IMPLEMENTED/TESTED/EXPERIMENTALLY_VALIDATED 均未升级；Phase 0 未开始 | G-DOC-07 |
| `THREAT_MODEL.md` | 补合成证据伪装实际充分性威胁与独立来源核验 | 形状约束通过不代表已实现 Broker 边界 | R03-* 接口；运行时 I05/I07 留待后续 |
| `docs/EXPERIMENT_PLAN.md` | 同步证据来源/工程测试边界与候选、确认分开评价 | 原四域、B0–B7、Oracle、消融/统计范围不变；实验仍 NOT_RUN | G-DOC-07 |
| `README.md` | 更新版本、裁决/组合配置及门禁入口 | 明确本轮范围和源完整性 | G-DOC-06 链接/版本检查 |
| `docs/DESIGN_GATE_PROTOCOL.md`（新增） | 自编可复核文档脚本，默认只读；可重建派生 Schema/示例和门禁报告 | 不安装运行时模块、不调用真实工具/模型、无外联 | 末轮只读重跑，检测派生产物 drift |
| `docs/DESIGN_VALIDATION.json`、`docs/BASELINE_GATE_RESULTS.json` | 保存实际设计检查数量、层次、反例与明确 NOT_RUN 项 | G-DOC 不替代 G0–G5；报告不计入实验数据 | 与协议只读重算结果一致 |
| `docs/BASELINE_FILE_CHANGES.json`、`docs/DESIGN_DELIVERY_MANIFEST.json` | 逐文件 old/new hash、版本/原因/影响/回归及本次交付哈希 | 提供可审阅变更，不生成 Git commit/PR | 逐文件 hash 复核；排除索引自引用 |
| `docs/history/design.1/` | 保存旧验证/交付报告、更新前 hash 及 18 份受影响设计文件快照 | 保留 design.1 事实和差异证据；不重写历史为已批准/已实现 | 与更新前 PRE_UPDATE_HASHES 逐字节哈希一致 |

## 2. D-02 配置决策落实

`REGEX → DICTIONARY → CONTEXT → VALIDATION → CROSS_CATEGORY_LINKAGE → MULTI_LABEL_MERGE` 已作为 composition const 固定。manifest 仅引用原来源，不将配置放进只读 `sources/`。8 个 cross 与 4 个 validator 文件逐一核对 SHA-256、源版本或继承的 M1 1.0.0 版本来源。11 个 validator ID 是“已声明 ∪ 被引用”的闭包，包含未被 regex 引用的 ICD validator，也包含 3 个缺定义 ID。

无定义 ID 的 definition_file/hash/version 为 null，status=UNRESOLVED；已有定义但未有代码的 8 个 ID 为 DECLARED_NOT_IMPLEMENTED。全部 implementation_version/hash 为 null。缺少可执行 validator 时仍须 UNKNOWN/CANDIDATE，不以登记存在代替 PASS。跨类共现只能提供关系候选，不能确定同主体。实际 loader/validator/关系推断尚未实现。

## 3. D-03 接口变化与兼容性

- ModuleResult 新增 EVIDENCE_UNAVAILABLE；可带不可执行 OptimizationResult，failure.code 必须同名。外层不能把该结果包装成 OK；合成结果用 PARTIAL，只有 READY_FOR_ENFORCEMENT 结果可为 OK。
- SufficiencyEvidence 新增必填 evidence_origin。SYNTHETIC_TEST 可包含模拟 trials/LCB 以验证求解逻辑，但不属于实际 M9 运行证据或实验样本。
- ResponsePlan 新增必填 plan_status/evidence_origin/evidence_status。NONE→EVIDENCE_UNAVAILABLE；SYNTHETIC_TEST→SYNTHETIC_TEST_ONLY；两者均 CANDIDATE_ONLY、assurance=INCONCLUSIVE、无 continuation token。无证据的 sufficiency_evidence_ref 显式 null，不伪造引用。
- READY_FOR_ENFORCEMENT 仅能搭配 M9_SANDBOX/M9_SUPPORTED 和非空证据引用；它仍只表示可送 Broker 独立验证。字符串/Schema 无法证明证据真实，Store 来源、整组合 fingerprint/LCB/权限/预算必须另验。
- Phase 3 可完成 M11 工程和逻辑测试；Phase 4 实际 Sandbox/Checkpoint Replay 运行仍只用 synthetic + Mock，接证据并复验完整链；Phase 5 才做完整研究统计。当前全部工程/运行/实验状态仍未开始。

design.1 旧计划缺必填状态/来源，禁止通过默认填 M9_SANDBOX 自动升级。后续 Phase 0 迁移必须创建新版本并重新校验，实际放行资格需重新建立；本轮没有运行时存量计划迁移。

## 4. D-04 接口变化与迁移

原 validation_status 完整保留；新 candidate_status 表示来源，confirmation_status 单独取 CONFIRMED/REJECTED/UNKNOWN。确认需要子类依据、证据、消歧版本，已配置的必需 validator 也须实际通过。仅关键词/共现不能确认；个人工资与就业薪酬分别消歧，有各自证据仍允许多标签。UNKNOWN 与明确 REJECTED 不混同。

旧 CONTEXT_CONFIRMED 不能直接迁为新 CONFIRMED，应重跑子类消歧；信息不足时 UNKNOWN。Schema 的局部约束只能检查字段和标记是否一致，不能证明语义证据真实。原 C1–C9、101 子类、6 个测试 expected 均未改变，不以修改真值迎合未来检测器。

## 5. 本轮新门禁结果与下一步

设计检查：82 个基础模型 + 15 个类型化结果，97 项 JSON 往返；47 项模型/Schema 拒绝反例；11 项正向回归；4 项来源登记篡改反例。具体每项校验层次和 G-DOC-01…07 结果以 `BASELINE_GATE_RESULTS.json` 与 `DESIGN_VALIDATION.json` 为准。

323 个源文件和两个 ZIP 保持原样。运行时模块编码、模块单元/集成测试、实际 M9 运行、Broker 真实隔离/拒绝、研究实验均未开展；G0–G5 未验收。后续工程批次按已批准顺序进入 Phase 0，不再重开 D-02/D-03 或整体架构。
