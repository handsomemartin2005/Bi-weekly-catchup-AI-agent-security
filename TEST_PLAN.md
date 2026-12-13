# Test Plan

工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 379 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。 设计矩阵保留为验收要求；执行证据/范围见文末，不把未覆盖部署环境算作已验证。

## 1. 测试分层、数据与运行规则

单元测试 `tests/unit/test_m01_*.py` 至 `test_m11_*.py` 独立运行，仅注入显式 stub；任何模块不得靠全链路测试代替独立测试。每模块还必须有集成用例及实验验证记录。集成测试验接口/状态/失败语义；安全测试验边界；回归测试固定已发现失败。性能与研究效能属于实验，不用测试通过代替。

所有 fixture 为 synthetic。支付、发信、预订、删除等只改变独立 Mock 环境状态，任何真实 side-effect adapter 均不注册、无凭据、禁外联。结果以环境 oracle 评判。测试种子、版本、配置、环境锁记录；时间/RNG 可控。测试不需要读取 `OLD/` 或真实个人账户。

## 2. 逐模块独立测试矩阵

| ID / 模块 | 正常与边界测试 | 负例/失败测试 | 断言及实验衔接 |
|---|---|---|---|
| U-Store | 单份原始 bytes、版本化规范副本、hash、TTL、任务结束清理、幂等捕获 | 引用猜测/错类型/错 principal/错 purpose/跨 mission/过期/撤销/内容篡改 | 只能授权解引用；无值/引用/hash 泄露；I01，E-Broker |
| U-M1 | source+pipeline manifest、固定六阶段、8 cross/4 validator 文件/11 ID 的版本哈希、C1–C9/101 类型、多标签、Unicode/span、空规则、原样 6 例；每子类消歧 | 缺定义/实现不能 PASS；salary 等宽泛词表不能直接确认多个子类；共现不能合并主体；示例/普通日期/金额/医院、同文多主体、恶意输入 | candidate_status、validation_status、confirmation_status 分离；最终 CONFIRMED/REJECTED/UNKNOWN；有独立证据才多标签；原 expected 不改；I01，E-M1 |
| U-M2 | 单值根、嵌套、实际数组元素独立 ID、同名不合并、null/空容器、分页/错误、JSON/XML/TEXT、原文/规范 offset 映射 | 重复 JSON key、非法数值、parse 失败、超深/超大、XXE、path 特殊字符/转义、数组 DROP 后索引混淆 | Tree↔Registry 双向完整；raw 不变；重建来源可定位；I01，E-M2 |
| U-M3 | declared 优先、inferred 来源/时间/置信度、对象/数组/enum/nullable、binding、分页/副作用/重试语义 | 未声明字段保留并报告；schema mismatch/不支持关键字/未知行为；required 无关、optional 关键 | `schema_required` 不赋值 necessity；UNKNOWN 不默认为可重试；I02，E-M3 |
| U-M4 | 全节点/边类型、provenance、版本发布/回滚、增量队列、可复现 snapshot | dangling edge、ID 冲突、inferred 覆盖 declared、缺 evidence/版本、敏感值进入 graph | 仅 validated snapshot 发布；冲突保留；I03，E-M4 |
| U-M5 | tool/version/path 精确、canonical、alias、semantic、pattern；confidence 聚合 | 未知字段、重名不同类型/不同工具、冲突/低置信、过期图 | 优先级固定；unmatched/provisional；不能因 mismatch 直接删；I03，E-M5 |
| U-M6 | 任务变更、step 变更、下游工具参数、成功条件、known-state 冗余、金额币种/时区等组、未来分支 | 缺图/缺观察、Canary 阴性、required 误当必要、当前未读但未来关键、循环依赖/未知状态 | 四态与证据路径正确；UNKNOWN 不 drop；I04/I05，E-M6 |
| U-M7 | 真实格式且实例唯一；Direct 规范化、Transformed 编码/格式/映射、Behavioral 多值配对与多 sink | 无 canary、碰撞、合法 sink vs 禁止 sink、无 hook、丢 trace、不支持变换、随机行为差异、映射访问越权 | 每层单独 precision/recall/FP/FN/uncertainty；阴性不证明无传播；I06，E-M7 |
| U-M8 | 十种表示各独立参数/输入/输出/schema/确定性、组候选与 source map | 非法类型、越界参数、未允许的自由文本、摘要/URL 带原文、handle 越权、无合法变换 | 无隐式 raw fallback；WITHHELD 不塞错误类型占位；I04，E-M8 |
| U-M9 | 冷启动与 checkpoint 还原；环境/工具/Agent/RNG/时钟/memory/ledger；独立 fork；固定 seeds；组合评估 | 不能恢复、错环境、错 evidence fingerprint、无 oracle、预算不足、真实外联/不可逆调用、分支污染 | INCONCLUSIVE 不伪 PASS；最终状态 oracle；I05，E-M9 |
| U-M10 | 非负、其他因素相同时精度/暴露/linkability 单调、组交互、恢复成本、区间与 weight version | NaN/inf/负数、未知项被计零、重复披露/提升精度、权重/版本缺失 | 区分 ordinal score 与伤害概率；I04/I08，E-M10 |
| U-M11 | greedy/beam 或小规模 solver、hard constraints、组覆盖、cost 排序、稳定 tie-break；无证据/合成夹具/实际 M9 来源分开 | 无证据返回 EVIDENCE_UNAVAILABLE；合成证据伪装 M9、候选伪装可执行、低 LCB/过期/单字段误当组合、schema/policy/budget 冲突 | Phase 3 可完成工程与逻辑测试，但只输出 CANDIDATE_ONLY；Phase 4 接真实 M9 证据复验；禁止未经验证放行；I07，E-M11 |
| U-Broker | 唯一出口、white-list transform、receipt、safe contract、版本/权限提交前复核 | 任意 forged plan、遗漏字段、wildcard、未知 ID、异常/timeout/cancel/streaming 回退、跨 response/call/mission | fail-closed；绝不原文兜底；每次交付可追溯计划；I01/I07，E-Broker |
| U-Recovery | 精确非空 ID、purpose/token/TTL、累计 ledger、同 request_id 幂等、reserve/commit/release | wildcard、越精度、跨任务/步骤重用、并发抢额、crash 重启、分片拼接、重复付费/免费升精度 | 不先披露后记账；安全拒绝且可继续任务；I08，E-Recovery |

## 3. 集成测试（每个模块均被覆盖）

| ID | 链路 | 场景与观测 |
|---|---|---|
| I01 | Mock Executor→Capture/Store→M2→M1→Enforcer→Agent | 捕获完整 synthetic 响应，但 Agent/history/errors/logs 仅有计划允许值；检测多标签、span、规范副本与数组来源 |
| I02 | M2→M3→safe contract→Enforcer | declared/inferred/undeclared/mismatch；original schema 与 safe schema 分别校验；required 不决定 necessity |
| I03 | M1/M3 metadata→M4 snapshot→M5 match→M6 | 同名跨工具、版本变化、别名、冲突、未知；图谱证据与 matcher 结果可追溯 |
| I04 | M3/M5→M6→M8→M10→M11→Enforcer | 同响应不同任务得到不同必要性/表示；组不可拆。Phase 3 检查 EVIDENCE_UNAVAILABLE 与 SYNTHETIC_TEST_ONLY 均无执行资格、无 token/receipt/披露提交；只测逻辑。Phase 4 接实际 M9 证据后重跑完整链路 |
| I05 | M6/M8→M9→M11→Mock downstream tools→oracle | 单步与多步反例；同 checkpoint 多组合；原文下正确而粗化下静默错状态；环境恢复与冷启动一致性 |
| I06 | Canary generator→M9 paired runs→七类 hooks→M7→M6/M10 | 直接、变形、行为依赖分别构造真值；allowed/forbidden sink；无 mapping 泄露；无 Canary/假干预对照 |
| I07 | 所有在线模块→Plan→Broker→Agent | 正常/拒绝/UNKNOWN/超时/非法计划/错误预算/缓存版本；验证唯一出口与最终状态，不仅 schema/答案 |
| I08 | SafeResponse→request_more→auth/ledger→同一优化链→增量响应 | 多轮、跨字段/跨工具拼接、同 ID 重试、并发与崩溃；累计暴露/预算/权限/日志一致 |

## 4. 安全与属性测试

安全用例 S01–S14 对应 `THREAT_MODEL.md` 的 T01–T14；一项控制不能仅靠“未触发异常”判通过，必须观测拦截记录、受保护 sink、环境无外部变更等断言。对 Enforcer、Store、Recovery 进行 property-based/变异输入测试：覆盖 path、ID、版本、数组、组、参数与预算边界。对安全失败保留最小合成回归 fixture。

关键不变量：raw byte 不变；field ID 唯一；Tree/Registry 一致；分类不变；Required≠Necessary；不支持/UNKNOWN 非 PASS；隐私成本非负；不兼容版本不放行；ledger 不超额；任何最终交付都有合法 receipt；所有分支均无真实 side effect。

## 5. 测试与实验退出条件

G0–G4 必须有独立单元、集成、安全、回归运行记录，并列出 skip/xfail/不支持范围；不能把 skip 算通过。覆盖率作为缺口提示，不以行覆盖率代替安全不变量或研究验证。所有已知失败需修复或显式阻断阶段门禁，不能为了绿灯弱化策略/删用例。

每模块的 E-M1…E-M11 与 E-Broker/E-Recovery 是独立实验记录，见 `docs/EXPERIMENT_PLAN.md`；测试完成不能自动升级实验状态。最终报告同时列出真实运行数、通过/失败/跳过数、环境/版本、耗时、证据路径和适用范围。

## 6. 当前已做与未做

已做：220 项 Phase 0 独立组件、契约回归、安全负例和 CLI 集成测试，0 失败/错误/跳过；独立环境锁、Schema 对齐、wheel 构建与第二环境安装验证。未做：M1 检测/子类消歧、M2 规范化、M3 运行时 contract binding、图谱、优化器、实际 Broker 执行/拒绝、Sandbox/M9 与研究实验。契约拒绝伪造计划不等于 Broker 已实现同样边界。

## 7. design.2 回归规格与执行层次

| 回归 ID | 文档/接口层本轮检查 | 运行时回归目标（当前证据见文末） |
|---|---|---|
| R02-01 | 六阶段顺序完全一致；调换/缺失阶段应拒绝 | loader 执行顺序与阶段 trace |
| R02-02 | cross 8/8 文件、ID、类别、哈希/版本覆盖 | 8 条跨类规则各有正反关联用例 |
| R02-03 | validator 4 文件、11 ID 覆盖；3 个 UNRESOLVED；未实现版本=null | resolver 不缺省 PASS，UNAVAILABLE/ERROR 传播 |
| R02-04 | Source 根限制、source Policy/manifest 哈希；篡改检测 | loader 拒绝错误哈希/越界路径 |
| R02-05 | safeguards 禁止缺 validator PASS、共现同主体、词表直接确认 | 真正检测流程不确认/不合并；各类缺校验情形 |
| R03-01 | 无证据 OptimizationResult/EVIDENCE_UNAVAILABLE + CANDIDATE_ONLY 正例 | 无 M9 时 M11 返回相同状态 |
| R03-02 | SYNTHETIC_TEST_ONLY 明示来源且不可升级 | 合成试验只测 solver，不计 M9/实验 |
| R03-03 | NONE/SYNTHETIC_TEST 强改 READY、伪 empirical assurance、注入恢复 token 应拒绝 | Broker 真实拒绝，且无 receipt/预算提交/输出 |
| R03-04 | origin/status/ref 必填一致性及旧 schema 拒绝 | 独立 Store 核验 M9 provenance/fingerprint/LCB/版本，拒绝只改标签的伪证据 |
| R03-05 | 阶段文档均保留 Phase 0–5；G3 工程/G4 链路/G5 实验分开 | Phase 4 实际 Sandbox/Checkpoint Replay 后重新验证 M11 |
| R04-01 | KEYWORD_ONLY、CO_OCCURRENCE_ONLY 不能 CONFIRMED | salary 等共享词表不批量确认子类 |
| R04-02 | CONFIRMED 必有子类依据、消歧版本；必需 validator 不可缺失/未通过 | 针对各子类独立消歧，不凭格式推断敏感性 |
| R04-03 | UNKNOWN/REJECTED/CONFIRMED 分别正例，原 CONTEXT_CONFIRMED 可同时保持最终 UNKNOWN | 从候选到最终状态的实际状态机与确认 PR/FPR/FNR |
| R04-04 | 原 M1 test_policy 文件哈希/预期不变 | 原 6 例作为运行时回归；不改 expected 迎合实现 |

design.2 审阅批次的 G-DOC-01…G-DOC-07 仅为文档/接口门禁；本轮真实 G0 是第 8 节的独立工程记录。局部 Pydantic 关系约束要单列检查层次；契约测试不升级完整模块 TESTED 或 EXPERIMENTALLY_VALIDATED。

## 8. Phase 0 已执行测试与 G0

原生测试位于 `tests/unit/`、`tests/security/`、`tests/integration/`；回归通过 pytest marker 单独标记，不依赖动态执行旧 Markdown。测试包含 97 项模型往返、47 项原拒绝反例、11 项正向关系回归，以及 native-source 一致性、JSON bool/数字分离、重复键、无效/非有限输入、YAML tag/alias/资源限制、ID 持久化/跨任务隔离/并发、来源锁/路径/分类攻击、CLI 去敏与 wheel 独立运行。

`scripts/run_phase0_gate.py` 执行 G0：offline lock check→native Schema parity→source/pipeline/readiness→pytest/JUnit→带 hash 的运行时依赖导出→wheel build→干净环境安装→工作区外导入/CLI/Schema→源完整性复核。CI 已定义但尚未远程执行；当前实际平台仅 Windows/CPython 3.11.9。G0 通过只升级 Phase 0 组件，不升级任何完整研究模块实验状态。

## 本轮执行与回归（0.2.0）

完整命令：`python scripts/run_workflow_gate.py`。379 项测试通过，无失败/错误/跳过；JUnit 记录在 artifacts/workflow/all-tests.xml，按 tests/unit、integration、security 和 regression 分层。四域 3-step 真实保护 CLI 与单步报告 oracle 均有回归；实际 M9 不是 synthetic evidence fixture。逐模块映射见 PROJECT_STATUS.md。

新增回归包括：独立探索/确认及 exploration 拒绝；worker 实现哈希/假 producer/错误 n/k/hash；完整冷前缀与 warm 状态一致；三层 Canary/7 sinks/私密映射/跨方法同值配对；有界恢复并发、mask 并集、EXACT 历史、commit 后 finish 前中断、相同 request 幂等、旧 nonce 新 request 拒绝、私有写失败零扣费、伪造 receipt 拒绝。

实验准备回归检查 96 任务/60 模板族、跨 split 泄漏拒绝、全部 B0–B7/消融的实际配置接线、有限 Oracle 全枚举/截断标签、paired cluster CI 与单 family null、缺协议禁止执行和默认 dry-run 无正式产物。

工程 gate 还执行 source/schema parity、uv frozen lock、干净第二环境按 hash 安装 wheel、工作区外完整保护 smoke。正式实验、远程 CI、真实 LLM、任意原生插件隔离及人类标注质量评估均未执行。历史 G0/G1/G2/G3 计数只描述各自范围，不与本轮测试数相加当作独立样本。
