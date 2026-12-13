# Module Interface Matrix — Design Contract

工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 379 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。 下表保留设计接口；实际同步方法与私有适配见文末。

## 1. 通用调用约定

所有模块接受 `AccessContext`（principal、mission、purpose、trace、deadline、budget revision）以及显式输入，不读取隐式全局任务状态。异步接口记为 `async name(...) -> ModuleResult[T]`。同步纯变换可以在实现中保留同步形式，但不能改变结果契约。

`ModuleResult[T]`：`status: OK | PARTIAL | INCONCLUSIVE | EVIDENCE_UNAVAILABLE | DENIED | ERROR`、`value: T | null`、`failure: ModuleFailure | null`、版本集。EVIDENCE_UNAVAILABLE 可携带非执行性 OptimizationResult，failure.code 同名；它不是 OK，不触发 Enforcer。错误只含 code、retryability、evidence_ref、trace_id，不含原文/反射输入/异常堆栈。UNKNOWN 不伪装为空列表或低分零值。

输出顶层必须含 `schema_version / rule_version / contract_version / graph_version / model_version / policy_version`；不适用版本显式 null，不省略。规则标签版本与 Pydantic 契约版本分开。每轮 pinned snapshot 固定，版本不兼容停止自动放行。授权撤销、token 过期和预算变化在 Enforcer 提交前重新检查。

## 2. 接口与依赖

| 模块 / 接口 | 明确输入 | 输出类型 | 依赖及作用域 | 失败语义 |
|---|---|---|---|---|
| Phase 0 M1 source loader `load_dictionary(project_root)` | 固定 source lock、源文件、pipeline manifest、版本化 parser limits | 只读 `DictionarySnapshot` 与静态报告 | 已实现；不执行六阶段检测或 validator | 解析/哈希/路径/分类/注册冲突拒绝；定义或实现不可用只报 UNAVAILABLE/UNKNOWN/CANDIDATE，不产生 PASS/放行 |
| Store `capture(ctx, raw_bytes, source)` | 仅 executor→capture 的瞬时 bytes；tool/mission/call 元数据 | `ResponseEnvelope` | 私有不可变存储；同一 call 幂等捕获 | hash/重复冲突则隔离；原文不回传 Agent |
| Store `resolve(ctx, ref, expected_kind)` | 不透明引用、授权 principal/purpose | 私有受控值视图，不进入通用 ModuleResult/审计序列化 | ACL、TTL、对象类型、mission、审计；不向不可信模块注入此接口 | `REF_DENIED / REF_EXPIRED / INTEGRITY_MISMATCH`；不可用即拒绝，绝不据引用存在性授权 |
| M1 `detect(ctx, fields, locale, rule_snapshot, pipeline_manifest)` | `FieldRegistry`、受限 resolver、locale、M1 固定源快照、`PipelineManifest` | `DetectionRegistry`；每条记录分离候选/格式验证/最终子类确认 | M2/规则/validator adapter；严格六阶段；辅助文件按版本和哈希绑定 | 缺 validator 保留 CANDIDATE/UNKNOWN，绝不默认 PASS；宽泛词表或共现不能直接 CONFIRMED；关系候选不自动合并主体 |
| M2 `normalize(ctx, envelope)` | Secure raw ref、source format | `NormalizedResponse`：Envelope+Tree+FieldRegistry | Store；原始副本不改；检测初始为空，之后以新版本绑定 | parse/unsupported 保留 quarantine；`NORMALIZATION_FAILED`；不返回原始字符串 |
| M3 `resolve_contract(ctx, tool, normalized)` | `ToolIdentity`、字段/树、declared source refs | `ResolvedContract`：ToolContract+ContractBinding+ValidationReport | registry、JSON Schema/OpenAPI、M2；declared 优先 | mismatch/unsupported/inferred 均显式记录；保留 undeclared 字段；无行为声明则 UNKNOWN |
| M4 `build_snapshot(ctx, source_refs, previous_version)` | M1/M2 metadata、M3 contracts、curated provenance | `GraphSnapshot` | 离线；只读原始源；发布前完整验证 | 未验证 snapshot 不发布；冲突保留；inferred 不覆盖 declared；增量队列独立 |
| M5 `match(ctx, normalized, detections, resolved_contract, graph)` | 当前 field_id 与指定版本 graph | `MatchedSubgraph` | M2/M3/M4；任务上下文仅受控匹配证据 | 低置信 unmatched/provisional；冲突显式输出；绝不据错误映射自动删字段 |
| M6 `assess(ctx, task, workflow, known, graph_match, contract, policy, budget, telemetry)` | `TaskSpec / WorkflowState / KnownState / MatchedSubgraph / ToolContract / PolicySnapshot / BudgetLedger / CanarySummary|null` | `NecessityAssessment` | M3/M5；依赖路径与组约束；历史披露 | 四态 NECESSARY/CONDITIONALLY_NECESSARY/UNNECESSARY/UNKNOWN；未知依赖保守进入候选验证，不直接 drop |
| M7 `generate(ctx, fixture_spec)` | 仅 synthetic episode spec、seed、类型/格式、允许/禁止 sink | `CanaryManifest`（mapping_ref 仅 evaluator 私有） | 私有 generator；Agent/optimizer 不见 ID/map | 生成失败不可退化成显眼 marker 并宣称 Enhanced Canary |
| M7 `observe(ctx, manifest, trace_ref, paired_runs)` | 受控多 sink trace、mapping_ref、配对 run refs | `CanarySummary` + `CanaryEvent[]` | Direct + Transformed + Behavioral 三条检测器；M9 配对运行 | UNKNOWN/INCONCLUSIVE 与检测覆盖一起返回；行为差异标依赖迹象，不等同语义泄露 |
| M8 `generate_candidates(ctx, fields, groups, necessity, contract, policy)` | 字段/字段组、M6 结果、原 contract/safe contract | `CandidateSet` | M2/M3/M6；白名单 spec/参数 | 无合法变换则 WITHHELD/无可行解；不自动 EXACT；输出不是自由生成文本 |
| M9 `checkpoint(ctx, runtime)` | Agent、环境、工具状态、RNG、时钟、memory/队列 | `CheckpointManifest` | 隔离 Mock env、完整性/版本 | 任一关键状态不能快照则 `CHECKPOINT_UNSUPPORTED`；不可只存文本 |
| M9 `evaluate(ctx, candidate_combination, checkpoint, evaluation_spec)` | `CandidateCombination`、相同 checkpoint、N/seeds/oracle/预算 | `SufficiencyEvidence` | M6/M8；独立分支；真正最终状态 oracle | 无 oracle/不可恢复/超预算/样本不足则 INCONCLUSIVE；真实副作用阻断 |
| M10 `score(ctx, candidates, detections, necessity, known, telemetry, trust, weights)` | 标签、精度、linkability、边界、传播、累计披露、权重快照 | `CostAssessment` | M1/M6/M7/M8；成本向量与区间 | 未校准/缺证据返回 uncertainty 与保守上界；未知不作零成本 |
| M11 `optimize(ctx, optimization_input)` | `OptimizationInput`：Task/Workflow/Fields/Detections/Contract/Match/Necessity/Candidates/Evidence/Costs/Policy/Budget/Known | `ModuleResult[OptimizationResult]`，可附 `ResponsePlan` 候选 | M3/M6/M8/M9/M10；Phase 3 完成工程接口/约束/求解；Phase 4 接实际 M9 证据复验 | 无证据返回 EVIDENCE_UNAVAILABLE + CANDIDATE_ONLY；合成夹具返回 PARTIAL + SYNTHETIC_TEST_ONLY；无可行解 NO_FEASIBLE_PLAN；不得自动放行 |
| Enforcer `enforce(ctx, envelope, plan, current_ledger)` | 原始 envelope、READY_FOR_ENFORCEMENT 计划、实际 M9 证据与最新授权/ledger | `SafeResponse` + 私有 `EnforcementReceipt` | 独立读取/核验 M9 证据来源、作用域和真实性；不能仅信任 plan 标记；再重新执行白名单变换 | CANDIDATE_ONLY、EVIDENCE_UNAVAILABLE、SYNTHETIC_TEST 一律拒绝执行；不能生成 receipt/token 或披露原文；其余验证失败同样 fail-closed |
| Recovery `request_more(ctx, request)` | `RequestMoreRequest`、token、当前 workflow/ledger | `RecoveryResult`：增量 SafeResponse 或拒绝 | 同 Broker→M6/M8/M9/M10/M11→Enforcer | scope/purpose/TTL/replay/预算失败拒绝；不可 wildcard/跨 mission/raw export |
| Adapter `deliver(ctx, receipt)` | Enforcer 已提交 receipt 的 safe response | Agent 上下文可见 payload | 只有这一出口可写受保护上下文；流式也必须先拦截 | 无拦截能力标 UNPROTECTED，受保护模式拒绝执行 |

## 3. 核心对象语义

### M1 六阶段与候选/确认分离（D-02/D-04）

`PipelineManifest` 单独登记 `REGEX → DICTIONARY → CONTEXT → VALIDATION → CROSS_CATEGORY_LINKAGE → MULTI_LABEL_MERGE`。组合文件位于 `dictionary/pipeline_manifest.yaml`，通过固定 source_root 引用原始 manifest/Policy；原始目录保持只读。8 个跨类文件、4 个 validator 定义文件逐份记录版本/哈希，8 个已有定义 ID 与 3 个仅被引用的 ID 均有条目；definition_version 与 implementation_version 分开，不将描述文件当代码。

`DetectionRecord.candidate_status=CANDIDATE` 表示候选来源；原 `validation_status` 保留为格式/上下文证据状态；新增 `confirmation_status=CONFIRMED|REJECTED|UNKNOWN`、`confirmation_basis`、`subcategory_confirmation_evidence`、`disambiguation_version`、`required_validator_ids` 与确认理由。源 policy 中 CONTEXT_CONFIRMED 不能直接映射为最终 CONFIRMED。后续图谱/成本模型读取确认状态并保留候选不确定性，不能将所有 DetectionRecord 都当作已确认。

宽泛词表仅命中 salary 时，C4.SALARY 与 C9.SALARY_EMPLOYMENT 可分别保留候选；是否确认须分别检查个人收入语境、雇佣/薪酬关系及主体。某子类证据不足返回 UNKNOWN，明确矛盾才 REJECTED。有各自证据时允许多标签。跨类共现仅建立关系证据，不建立确定同主体断言。缺必需 validator、未完成子类消歧、仅 KEYWORD_ONLY/CO_OCCURRENCE_ONLY 时禁止 CONFIRMED。

### M2 稳定定位

树负责对象/数组/字段的结构；Flat Registry 负责每个实际值的位置与引用，两者通过 node_id/field_id 双向绑定。单值根也有 FIELD 节点；空对象/数组仍有树节点。数组 primitive 和 object leaf 每实例独立 field_id。JSON Pointer 是原始源位置，不是数组变换后的显示位置。

相同 tool_call 的幂等重试以持久化 ID 表复用 ID；同值不同字段不合并；跨响应新 ID 用 provenance 边关联。不将敏感值明文或其低熵 hash 编入 ID。规范化副本带原字段/转换版本/完整性/offset map；Detection span 是原始 Unicode code point 的 `[start,end)`，经过 NFKC 的匹配必须回映射，不能拿 UTF-16 或 byte offset 混用。

### M3 与 M6 的边界

`SchemaField.schema_required` 和 `ContractBindingItem.schema_required` 属于结构事实，来源 DECLARED/INFERRED 必填；M6 的 `NecessityItem.status` 是任务判断。required 高敏字段也可能不必要；optional 字段也可能决定后续正确性。Schema 原始 required 不自动成为 safe response 的 required，变化必须由显式 safe contract 许可。

### M4/M5 关系可信度

图节点/边采用架构规定的全部类型；每条边有 source、evidence refs、confidence、DECLARED/VERIFIED/INFERRED。发布 graph_version 对应不可变 snapshot/hash。匹配输出保留 exact/alias/semantic/pattern 区分、unmatched、conflicts；推断信息不拥有删除或放行权限。

### M6/M9 充分性与必要性

M6 输出字段/组依赖路径与不确定性，不能凭分数替代 M9 的最终状态试验。M9 测评对象是完整候选组合，包含关键组和恢复策略；若仅有单字段试验，assurance 明确局限，不可用于全计划自动通过。LCB、N、seed scope、oracle、task/checkpoint/environment/versions/known-state/budget 等均绑定 evidence fingerprint。

`SufficiencyEvidence.evidence_origin` 必填 M9_SANDBOX 或 SYNTHETIC_TEST。SYNTHETIC_TEST 可携带模拟 trial/LCB 以测求解逻辑，但永不计为实际任务充分性、M9 执行次数或实验样本。来源标记还须由独立 Store provenance 复核，不能自行改字符串升级。

`OptimizationResult.status=EVIDENCE_UNAVAILABLE` 时，外层 ModuleResult 同名状态、failure.code 同名，可附 CANDIDATE_ONLY 计划；其 evidence_origin=NONE、evidence_status=EVIDENCE_UNAVAILABLE、sufficiency_evidence_ref=null。使用合成夹具时为 SYNTHETIC_TEST_ONLY，计划仍 CANDIDATE_ONLY。两者 assurance 均 INCONCLUSIVE、continuation_token_ref=null，不能进入重建/执行/预算提交。

只有实际 M9 整组合证据满足充分性门禁，计划才可标 READY_FOR_ENFORCEMENT、M9_SUPPORTED、M9_SANDBOX；这仅是待 Broker 验证资格，不等于执行许可。Phase 4 还要复验约束、状态/版本/fingerprint 与证据真实性。Phase 3 的工程完成、Phase 4 的链路验证、Phase 5 的实验验证分别记账。

### M7 三层测量

Direct 覆盖原文/规范化/大小写/空白/标点；Transformed 覆盖版本化的编码、格式、摘要/替换映射，每类单独计覆盖；Behavioral 使用多个替代值的配对反事实并控制其他随机源，记录下游参数/动作/最终状态差异及对照噪声。无观测、无 hook、无 trace、检测不支持、结果阴性必须可区分。Canary 真值映射不进入 Agent 或 optimizer 的可见上下文。

### M8/M11 选择与重建

十种表示为 EXACT、DROP、MASKED、BOOLEAN、ENUM、RANGE、AGGREGATE、COARSE_TEXT、OPAQUE_HANDLE、WITHHELD。spec 必含类型、输出 schema、参数白名单、精度、可逆性与验证规则。COARSE_TEXT 先采用受控抽取/模板；任何未来模型摘要也要做泄露与充分性验证，不能直接发布。

`ResponsePlan.field_decisions + group_decisions` 的覆盖必须完整且无冲突；遗漏字段不能隐式放行，未知 ID/非法路径一律拒绝。聚合/组表示通过 source_map 指明多对一。WITHHELD 是可受限恢复的状态，DROP 是结构移除；两者不输出原文占位符。OPAQUE_HANDLE 不等于 raw reference，能力范围单独受控。

`ALLOW` 只对应 EXACT；`TRANSFORM` 对应非 EXACT/DROP/WITHHELD 的七种变换；`WITHHOLD` 对应 WITHHELD；`DROP` 对应 DROP。Enforcer 复核 candidate/spec/参数绑定，防止通过 transformation_parameters 藏任意输出。

## 4. 恢复、预算与审计协议

RequestMoreRequest 使用非空、去重 field_id 精确集合；MVP 不开放 path selectors，基线允许二选一。token 绑定 mission/call/step/allowed-fields/max precision/purpose/expiry/nonce 与 ledger revision；服务端保留 token_ref，Agent 只持 opaque token。预算原子 reserve→enforce→commit，失败 release；并发与 crash 恢复有持久记录，相同 request_id 幂等。

DisclosureLedger 累计原字段、表示精度、可恢复组合与跨工具 linkability；重复相同披露不重复收费，但更高精度/新增组合不是免费。权限是每次强制约束，不因已付预算而放宽。预算不够就拒绝；不能先注入响应再扣账。

AuditEvent 仅记录预先定义的 ID、code、版本、成本和状态；不接收任意字符串 metadata。普通日志不包含 user_goal、路径键名、SecureRef、token、内容 hash、异常对象、canary map 或原始值。实验 trace 在受控存储，用独立权限和保留策略。

## 5. 失败码最小集

`VERSION_INCOMPATIBLE, REF_DENIED, REF_EXPIRED, INTEGRITY_MISMATCH, NORMALIZATION_FAILED, FORMAT_UNSUPPORTED, RULE_INVALID, VALIDATOR_UNRESOLVED, CONTRACT_MISMATCH, CONTRACT_UNSUPPORTED, GRAPH_INVALID, GRAPH_UNMATCHED, DEPENDENCY_UNKNOWN, TRANSFORM_INVALID, CHECKPOINT_UNSUPPORTED, REPLAY_DIVERGED, SANDBOX_SIDE_EFFECT_BLOCKED, ORACLE_UNAVAILABLE, EVIDENCE_UNAVAILABLE, INSUFFICIENT_EVIDENCE, COST_UNCERTAIN, NO_FEASIBLE_PLAN, PLAN_INVALID, SCHEMA_INVALID, POLICY_DENIED, BUDGET_EXCEEDED, RECOVERY_SCOPE_INVALID, RECOVERY_TOKEN_INVALID, UNPROTECTED_TOOL, TIMEOUT`。

格式检查不能替代授权；算法重试不能重放有未知副作用的外部调用；返回 ERROR 时也必须通过 Broker 的最小错误出口。

## 实际原生方法与兼容边界（0.2.0）

| 模块 | 原生方法/产物 |
|---|---|
| Store/Capture/M2 | SecureStore.capture/value/get_json；ResponseCapture.capture→CapturedResponse；Normalizer.normalize→NormalizedResponse |
| M1 | SensitiveDetector.detect(ctx, FieldRegistry, personal_field_ids, semantic_labels)→DetectionRegistry |
| M3 | ContractResolver.resolve(ctx, ToolSpec, normalized, document)→ContractResolution（core 为 ResolvedContract） |
| M4/M5 | GraphBuilder.build→GraphSnapshot；GraphRepository.publish/rollback；GraphMatcher.match→MatchedSubgraph |
| M6 | NecessityAnalyzer.assess→NecessityAnalysis（core + FieldGroup） |
| M7 | EnhancedCanary.generate/observe/behavioral_pairs；map 只在私有 Store，配对熵 key 不进入 Agent |
| M8/M10 | RepresentationLibrary.generate→CandidateRegistry；transform；PrivacyCostModel.assess→CostAssessment |
| M9 | CheckpointManager.create/restore；SandboxEvaluator.evaluate→Evaluation（core SufficiencyEvidence + 私有 ref/runs）；EvidenceAuthority.validate |
| M11 | ConstrainedOptimizer.proposals/optimize→ModuleResult[OptimizationResult] |
| Broker/Recovery | Enforcer.enforce→SafeResponse/EnforcementReceipt；DisclosureLedger reserve/quote/commit/finish；WorkflowEngine.request_more |
| Workflow | WorkflowEngine.run→EpisodeResult(summary, private_trace)；IsolatedAgent.decide 只接收公共任务/安全 frame |

设计表的 async façade 未声称作为服务部署；本地同步模块保留 core DTO，组合 dataclass 携带受控额外状态。拒绝抛出闭合 PrivacyError，由 CLI/工作流转换为最小错误；M11 保留正式 ModuleResult。唯一保护出口还核对 ledger 中原子保存的完整 receipt，单有 safe_ref 或 READY 标记不足以交付。

私有 sufficiency-receipt-v1 增加 implementation_hash、trial_role、observations_hash/core_runs_ref，Enforcer 要求 CONFIRMATION；这些不是 Agent-facing Schema 迁移。另见 DATA_SCHEMA/RUNTIME_PRIVATE_RECORDS.md。
