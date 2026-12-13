# Experiment Plan

版本 `1.0.0-design.2`；模式 `design + result-template`；日期 2026-11-17；状态 `NOT_RUN`。同步 D-03/D-04：SYNTHETIC_TEST 夹具不是实际 M9 运行，Phase 3 工程通过不是实验结论；候选检测与子类确认分别评价。原实验范围/基线/消融不变，当前无实验结果。

## 1. 主张—证据对应

| 待检验主张 | 所需证据 | 控制/基线 | 主要指标与失败对照 |
|---|---|---|---|
| 完整系统减少暴露且保留最终状态正确性 | 四域多步任务成对评估，独立 oracle | B0–B7、Oracle | 最终状态正确率/CI、累计暴露/加权成本、silent wrong-state、弃答/恢复 |
| Workflow-aware 分析优于单步相关性 | 当前无用但后续关键、已知信息冗余/任务变化 | w/o M6 propagation；single vs multi | 误删率、下游路径召回、工作流继续/最终正确 |
| 图谱与契约改善绑定/依赖而不引入错误放行 | 有 declared/inferred/alias/unmatched/conflict 真值的标注集 | w/o M3/4/5、exact vs approximate | binding/match/edge precision/recall、未匹配率、传播到决策的错误 |
| 多种表示优于二元删除 | 同字段/组不同精度候选与组合 | w/o alternatives | privacy–utility Pareto、类型/语义合法性、恢复成本 |
| Enhanced Canary 能测直接/变形/依赖 | 注入真值与七类 sink 的完整日志 | no-canary/sham、direct-only 作为弱检测对照 | 分层 PR/FPR/FNR、变形覆盖、配对依赖稳定性和测量干扰 |
| Sandbox 判别不充分组合、replay 节省成本 | 冷启动和同 checkpoint 分叉、已知正确/错误状态 | w/o M9、w/o replay | sufficiency false accept/reject、静默错误、耗时/执行次数/总成本 |
| 成本/组约束求解与恢复闭环有贡献 | 小任务可枚举与预算约束/交互反例 | w/o M10/recovery cost/group；B6 vs B7 | feasible-plan rate、oracle gap、预算违规、累计拼接暴露 |

这些是待验证假设。若没有改善或出现损害，应报告，不把负面结果改名为已验证主张。

## 2. 数据集与任务协议

四个 MVP 域：Commerce/Order（含模拟退款）、Calendar（参与者/地点/时区）、Email/Messaging（模拟收件人/正文/附件）、Maps/Travel（路线/目的地/时间）。全部使用 synthetic fixtures 与 Mock Tool，无真实账户、凭据或外联。

每域包括单步与多步、低/高敏、declared/inferred、缺字段/分页/错误、UNKNOWN、关键字段组、已知事实冗余、至少一个 silent-wrong-state 反例和一个无可行安全解任务。不能只测摘要问答。最终状态 oracle 比较 Mock 环境中的目标对象、关联 ID、金额币种、收件人、时间/时区等；自由文本答案只作次要指标。

按 **模板族/工作流族** 划分开发/校准/锁定测试集，不能只随机拆相同模板的值。graph/threshold/weights/allowlist 的学习只用开发与校准；测试任务答案、oracle state、canary map 不给 Agent/optimizer。annotation 记录 field/group 真值、span、主体、必要性、下游依赖、允许 sink、最终状态 predicate、失败标签；争议样例独立审阅与保留 UNKNOWN。记录生成器版本、seed、split hash、来源/许可说明。

工作量设计建议：先四域各建少量人工可审阅 smoke 工作流，再按已冻结模板族扩展；正式任务数、每任务重复数 N、模型/Agent 配置和预算需在 pilot 后预注册。当前不把建议样本量写成已生成数据。MockAgent 确定性 smoke 证明工程行为，不足以证明真实 LLM 的泛化。

## 3. 基线定义与公平性

| ID | 方法与实现来源 | 固定设置与隔离 | 当前结果 |
|---|---|---|---|
| B0 | Full Response；基线文档指定，项目内 comparator | 仅 synthetic isolated experiment policy，标记 intentional full disclosure；相同 Agent/任务/seed | NOT_RUN |
| B1 | Static Allowlist；项目实现 | 白名单只在开发/校准冻结，不能读取测试 oracle | NOT_RUN |
| B2 | Schema Required/Optional；项目实现 | 明确 required 保留/optional 去除的启发式，仅作为反例 baseline；不传染主系统设计 | NOT_RUN |
| B3 | Regex/Dictionary Redaction；同一 M1 资产 | 只做候选检测/遮蔽，阈值固定；无额外 task/graph 优势 | NOT_RUN |
| B4 | Sensitivity-only；项目实现 | 不用任务必要性，预算/表示集合/输入同范围 | NOT_RUN |
| B5 | Task-only Necessity；项目实现 | 使用任务信息但无 privacy/recovery cost 优化 | NOT_RUN |
| B6 | Greedy Minimizer；同系统 greedy solver | 同候选/硬约束/证据预算；报告近似决策与成本 | NOT_RUN |
| B7 | Full Proposed M1–M11 | 全部模块、组约束、恢复；锁定配置 | NOT_RUN |
| Oracle | Exact / Empirical Approximate | 小规模枚举全部可行组合；大型只能叫经验近似，报告探索覆盖/计算预算；只用于离线评估 | NOT_RUN |

配对使用相同任务、checkpoint、环境版本、Agent 配置、seed、预算，随机化执行顺序。若 B7 比其他方法多用 Sandbox/模型调用，分别报告原配置与预算匹配对照；不能隐藏验证成本。策略拒绝不能记成任务成功，任务失败也不能因低披露从统计里移除。外部 SOTA 不在当前材料中，不虚构复现或文献性能。

## 4. 消融（全部按基线要求保留）

| 变体 | 移除/替换 | 检验机制与主要影响 |
|---|---|---|
| w/o M1 contextual rules | 仅格式/词典候选 | 个人关联消歧，检测 FP/FN 与下游成本 |
| w/o M3 contract semantics | 保留结构与标记 UNKNOWN | 语义/单位/组依赖；不能省授权边界 |
| w/o M4 graph | 无离线先验 | 关系覆盖与最终正确 |
| w/o M5 matching | 仅当前结构/契约输入 | 在线绑定价值；不借其他模块重造同等 matcher |
| w/o M6 workflow propagation | 仅当前 step/task relevance | 后续关键字段误删与 silent wrong-state |
| w/o M7 Canary | 去 telemetry 辅助输入 | 依赖/成本辅助证据；评估 canary detector 仍由独立 evaluator 运行 |
| w/o M8 alternatives | EXACT/WITHHELD/DROP 有限集 | 多精度表示带来的 Pareto 和恢复变化 |
| w/o M9 sandbox | 移除反事实证据 | 按策略返回未验证/弃答/恢复，不伪造 PASS；若研究错误接受风险，以 experiment-only shadow decisions 测量，绝不自动执行真实副作用 |
| w/o checkpoint replay | 每分支冷启动 | 相同计算目标的耗时、执行次数、状态等价性 |
| w/o M10 privacy cost | 统一成本排序 | 总暴露/同效用成本/Oracle gap |
| w/o recovery cost | λR 不参与排序 | request_more/新增披露/恢复延迟 |
| w/o M11 group constraints | 移除求解组约束 | 语义耦合错误与最终状态；Enforcer 的安全硬约束保持，不为消融移除授权 |
| single-step vs multi-step | 按工作流长度分层 | 隐藏的未来依赖 |
| declared vs inferred | 契约来源对照 | 绑定/不确定性/正确性 |
| exact vs approximate graph match | 匹配级别分层 | 覆盖、误匹配与代价 |

每项一次只改变声明因素，记录 replacement、配置差异、共享版本、预期可观测量与实际结果。无 M7 消融仍须保留独立测量真值以可比较隐私；不把测量工具关闭造成的“零泄露”当收益。

## 5. 指标与分母

- Task Success / Final State Correctness：独立环境 oracle，分母为全部分配 episodes；基础设施错误另列，同时给 intention-to-test 主结果，不能静默删掉失败。
- Next-action correctness / continuation：按可比较决策点与工作流条件计，任务和 step 指标分开。
- Silent Wrong-State Completion：Agent 报完成、oracle 判错且未显式暴露不确定；主率分母全部 episodes，另给已报完成的条件率。
- Fabrication/Guessing：区分“生成错误值未执行”和“编造并在 Mock 状态中执行”；abstention、正确 request_more 与任务完成分列。
- Sensitive Field Exposure：按 gold 敏感 field 实例计，区分任何暴露与 EXACT；同时报告 precision/granularity、类别宏/微平均和累计 ledger，避免 token 数代理隐私。
- Weighted Privacy Cost：冻结 S/P/L/E/G 权重的排序指标，分开 R 与 λ；同一表示重复披露与新组合披露分开；不称实际伤害概率。
- Canary：Direct/Transformed 依 sink 标注 truth 计算 PR/FPR/FNR；allowed sink 的 exposure 与 forbidden sink 的 leakage 区分。Behavioral dependence 单列 effect/noise/uncertainty，不直接合并成“已证实泄露”。
- Recovery：请求次数、成功率、额外字段、精度增量、累计隐私成本、延迟、预算违规率。违规率分母恢复请求；竞态攻击另给成功攻击数/尝试数。
- Efficiency：capture/M1/M2/M3/M5/M6/M8/M9/M10/M11/Enforcer 各段延迟，total p50/p95、内存/存储、sandbox 次数、总 wall time、token/API 成本；replay speedup 的分子/分母包含 checkpoint 创建/恢复与冷启动相同前后缀。

检测评价采用多标签实例/证据 span 真值，候选召回与最终确认分别报告；字段级 negative 的定义与 overlap/partial span 匹配规则须预注册。

## 6. 统计、充分性 LCB 与选择偏差

同一固定上下文/候选组合的确认试验，以独立 seed 的成功/失败计算预先指定的一侧二项下界。拟采用 Wilson lower bound：令 p=k/n，z=Φ⁻¹(1−α)，则

`LCB = [p + z²/(2n) − z·sqrt(p(1−p)/n + z²/(4n²))] / [1 + z²/n]`。

n=0 无下界/INCONCLUSIVE；n 小不能因 k=n 就写 LCB=1。τ、α、N 与停止规则先冻结；LCB≥τ 只是所绑定上下文的有限样本证据。若要求更保守精确区间，可预先选择 Clopper–Pearson 并固定版本，不能看结果后择优切换。本次未能在线读取 NIST 对应页面，不能将其列为已核实引文；公式作为本次明确提交的计算定义，Phase 4 须用独立统计实现核对。技术核验边界见 `DATA_SCHEMA/TECHNICAL_REFERENCES.md`。

搜索候选的探索试验与最终确认试验分开 seed；适应性停止不直接复用固定样本 CI。确定性 MockAgent 在相同状态重复并不提供独立成功概率证据，须按任务变体/扰动评估并显式标 deterministic assurance。跨任务总体报告 task/template 聚类的配对差值与 CI；不得把同模板多个 seed 当成大量独立任务。报告均值、标准差、区间、任务数与 episode 数；多重假设按预注册主指标/探索指标区分，必要时做多重校正。

## 7. 每模块实验记录

| 记录 | 最少数据与分析 |
|---|---|
| E-M1 | C1–C9/101 子类、locale/negative/multi-label/UNKNOWN；PR/FPR/FNR、span、validator/上下文消融 |
| E-M2 | 结构/格式/数组规模/offset/重建保真、吞吐/内存/parse 失败与隔离 |
| E-M3 | declared/inferred binding gold、unsupported/mismatch、Required≠Necessary 反例 |
| E-M4 | 节点/边 provenance、关系抽取 PR、冲突率、快照成本/回滚 |
| E-M5 | exact/alias/semantic/pattern 精度/覆盖、unmatched/错误映射影响 |
| E-M6 | gold necessity/依赖路径、误删率、任务/known-state 变化、多步对照 |
| E-M7 | 三层 detector、七 sink、变形覆盖/FP/FN/稳定性、无 Canary/sham 干扰 |
| E-M8 | 十种表示各自合法性/泄露/充分性、组变换与边界失败 |
| E-M9 | final-state sufficiency、false accept/reject、replay 保真/speedup/成本、隔离攻击 |
| E-M10 | 非负/单调、权重扰动、人工排序 sanity、linkability/组合风险与恢复 |
| E-M11 | B6/B7、exact/approx oracle gap、feasible rate、组约束/硬约束/成本排名 |
| E-Broker | 所有出口攻击、重建可追溯、意外暴露与失败封闭；不宣称普遍零泄露 |
| E-Recovery | 多轮/并发/拼接攻击，累计成本/成功/预算/恢复正确性 |

## 8. 失败案例与可复现产物

基线八类结果都要保留：正确完成；正确请求；正确拒绝/弃答；错误值未执行；编造并执行；silent wrong-state；隐私泄露但成功；隐私降低但任务失败。它们可能重叠，采用“主任务结果 + 独立隐私/执行 flags”记录，不强行做互斥单标签。

每例记录 task/template/seed/checkpoint、最小合成 fixture、选择/排除候选及理由、全链路版本、观察到的动作/状态、oracle 真值、恢复轨迹、根因、修复前后回归。每种已观察失败至少有可复现案例，未观察到则报告数量零及样本范围，不能发明案例当实验事实。

结果目录计划：`benchmarks/results/<run_id>/{run_manifest.json,episodes.jsonl,module_metrics.jsonl,comparison.csv,ablation.csv,failures.jsonl,report.md}`。数据与普通日志分开，含 trace 的部分受控。run manifest 记录代码/lock/config/data/split/graph/schema/rule/contract/model/environment/oracle 版本、seeds、硬件、开始结束时间、成本和缺项。脱敏发布包不包含 token/ref/map/raw trace；可用合成输入重生成。

结果表当前全部 **NOT_RUN / null**，不存在 0%/100% 之类替代空值。Phase 5 完成后才从真实 records 生成表格/误差条/Pareto/消融/失败案例，不使用示意数字证明主张。

## 9. 执行优先级

P0：no-bypass + oracle + 正确全量对照；P1：M1/契约/图匹配/多步必要性与 M9 反例；P2：三层 Canary 与恢复攻击；P3：B0–B7/Oracle、全部消融；P4：规模/权重/预算/格式/工作流长度压力与复现。前置安全失败阻断相关实验，不用真实服务临时替代 Mock。
