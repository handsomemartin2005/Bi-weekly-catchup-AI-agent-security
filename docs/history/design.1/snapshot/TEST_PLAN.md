# Test Plan

版本 `1.0.0-design.1`；日期 2026-11-17；状态：计划，所有模块测试均未开始。

## 1. 测试分层、数据与运行规则

单元测试 `tests/unit/test_m01_*.py` 至 `test_m11_*.py` 独立运行，仅注入显式 stub；任何模块不得靠全链路测试代替独立测试。每模块还必须有集成用例及实验验证记录。集成测试验接口/状态/失败语义；安全测试验边界；回归测试固定已发现失败。性能与研究效能属于实验，不用测试通过代替。

所有 fixture 为 synthetic。支付、发信、预订、删除等只改变独立 Mock 环境状态，任何真实 side-effect adapter 均不注册、无凭据、禁外联。结果以环境 oracle 评判。测试种子、版本、配置、环境锁记录；时间/RNG 可控。测试不需要读取 `OLD/` 或真实个人账户。

## 2. 逐模块独立测试矩阵

| ID / 模块 | 正常与边界测试 | 负例/失败测试 | 断言及实验衔接 |
|---|---|---|---|
| U-Store | 单份原始 bytes、版本化规范副本、hash、TTL、任务结束清理、幂等捕获 | 引用猜测/错类型/错 principal/错 purpose/跨 mission/过期/撤销/内容篡改 | 只能授权解引用；无值/引用/hash 泄露；I01，E-Broker |
| U-M1 | 全 manifest、C1–C9/101 类型、多标签/UNKNOWN、Unicode/span、空 regex/dictionary、6 个原样测试 expected、跨字段归属 | 缺 validator、错误日期/checksum、公共电话/示例/普通日期/金额/医院、同文多主体、恶意 YAML/重复键、长输入 regex 超时 | 候选/格式/上下文分开；缺定义不 PASS；不改 expected 迎合实现；I01，E-M1 |
| U-M2 | 单值根、嵌套、实际数组元素独立 ID、同名不合并、null/空容器、分页/错误、JSON/XML/TEXT、原文/规范 offset 映射 | 重复 JSON key、非法数值、parse 失败、超深/超大、XXE、path 特殊字符/转义、数组 DROP 后索引混淆 | Tree↔Registry 双向完整；raw 不变；重建来源可定位；I01，E-M2 |
| U-M3 | declared 优先、inferred 来源/时间/置信度、对象/数组/enum/nullable、binding、分页/副作用/重试语义 | 未声明字段保留并报告；schema mismatch/不支持关键字/未知行为；required 无关、optional 关键 | `schema_required` 不赋值 necessity；UNKNOWN 不默认为可重试；I02，E-M3 |
| U-M4 | 全节点/边类型、provenance、版本发布/回滚、增量队列、可复现 snapshot | dangling edge、ID 冲突、inferred 覆盖 declared、缺 evidence/版本、敏感值进入 graph | 仅 validated snapshot 发布；冲突保留；I03，E-M4 |
| U-M5 | tool/version/path 精确、canonical、alias、semantic、pattern；confidence 聚合 | 未知字段、重名不同类型/不同工具、冲突/低置信、过期图 | 优先级固定；unmatched/provisional；不能因 mismatch 直接删；I03，E-M5 |
| U-M6 | 任务变更、step 变更、下游工具参数、成功条件、known-state 冗余、金额币种/时区等组、未来分支 | 缺图/缺观察、Canary 阴性、required 误当必要、当前未读但未来关键、循环依赖/未知状态 | 四态与证据路径正确；UNKNOWN 不 drop；I04/I05，E-M6 |
| U-M7 | 真实格式且实例唯一；Direct 规范化、Transformed 编码/格式/映射、Behavioral 多值配对与多 sink | 无 canary、碰撞、合法 sink vs 禁止 sink、无 hook、丢 trace、不支持变换、随机行为差异、映射访问越权 | 每层单独 precision/recall/FP/FN/uncertainty；阴性不证明无传播；I06，E-M7 |
| U-M8 | 十种表示各独立参数/输入/输出/schema/确定性、组候选与 source map | 非法类型、越界参数、未允许的自由文本、摘要/URL 带原文、handle 越权、无合法变换 | 无隐式 raw fallback；WITHHELD 不塞错误类型占位；I04，E-M8 |
| U-M9 | 冷启动与 checkpoint 还原；环境/工具/Agent/RNG/时钟/memory/ledger；独立 fork；固定 seeds；组合评估 | 不能恢复、错环境、错 evidence fingerprint、无 oracle、预算不足、真实外联/不可逆调用、分支污染 | INCONCLUSIVE 不伪 PASS；最终状态 oracle；I05，E-M9 |
| U-M10 | 非负、其他因素相同时精度/暴露/linkability 单调、组交互、恢复成本、区间与 weight version | NaN/inf/负数、未知项被计零、重复披露/提升精度、权重/版本缺失 | 区分 ordinal score 与伤害概率；I04/I08，E-M10 |
| U-M11 | greedy/beam 或小规模组合 solver、hard constraints、组覆盖、cost 排序、稳定 tie-break、reason/evidence | 无可行解、低 LCB/无证据、过期上下文、单字段 PASS 误当组合 PASS、schema/policy/budget 冲突 | ResponsePlan 完整可重建；无证据不给自动放行；I07，E-M11 |
| U-Broker | 唯一出口、white-list transform、receipt、safe contract、版本/权限提交前复核 | 任意 forged plan、遗漏字段、wildcard、未知 ID、异常/timeout/cancel/streaming 回退、跨 response/call/mission | fail-closed；绝不原文兜底；每次交付可追溯计划；I01/I07，E-Broker |
| U-Recovery | 精确非空 ID、purpose/token/TTL、累计 ledger、同 request_id 幂等、reserve/commit/release | wildcard、越精度、跨任务/步骤重用、并发抢额、crash 重启、分片拼接、重复付费/免费升精度 | 不先披露后记账；安全拒绝且可继续任务；I08，E-Recovery |

## 3. 集成测试（每个模块均被覆盖）

| ID | 链路 | 场景与观测 |
|---|---|---|
| I01 | Mock Executor→Capture/Store→M2→M1→Enforcer→Agent | 捕获完整 synthetic 响应，但 Agent/history/errors/logs 仅有计划允许值；检测多标签、span、规范副本与数组来源 |
| I02 | M2→M3→safe contract→Enforcer | declared/inferred/undeclared/mismatch；original schema 与 safe schema 分别校验；required 不决定 necessity |
| I03 | M1/M3 metadata→M4 snapshot→M5 match→M6 | 同名跨工具、版本变化、别名、冲突、未知；图谱证据与 matcher 结果可追溯 |
| I04 | M3/M5→M6→M8→M10→M11→Enforcer | 同响应不同任务得到不同必要性/表示；组不可拆；Phase 3 仅测试夹具证据，绝不计实验；Phase 4 换真 M9 再跑 |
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

已做：原始资料解析/路径/ID/标签/regex 编译静态核对，以及本设计交付的 Schema 草案一致性检查（具体结果见 `docs/DESIGN_VALIDATION.json`）。未做：任何 runtime 模块单元/集成测试、隔离安全验证、检测性能测量、对比或消融实验。不存在可冒充已通过的测试输出。
