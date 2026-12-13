# 实验准备与停止边界

工程 `0.2.0`，协议 `study-protocol-v1`，日期 2026-11-18。已完成首批校准试跑和单任务组件诊断。完整校准与锁定测试集实验尚未执行。本文描述工程准备门禁和后续完整实验的协议。[Phase 5 试跑记录](PHASE5_PILOT.md)

## 1. 产物与可复现入口

| 入口 | 实际产物/行为 |
|---|---|
| `study prepare --output <tasks.jsonl>` | 生成纯合成 StudyCase、私有 gold 标注和 dataset manifest；已有文件拒绝覆盖 |
| `study validate --dataset <tasks.jsonl>` | hash、synthetic-only、唯一 ID、模板族与模板 hash 的 split 隔离 |
| `study plan --dataset ...` | 固定任务/seed 配对，随机化方法顺序；导出全部 jobs；不执行 |
| `study run --dataset ...` | 默认同样只检查计划；不建正式目录、不启动 Agent |
| `study run ... --execute --protocol ... --canary-key ... --output <new_dir>` | 确认性运行使用 FrozenProtocol。`--mode calibration` 使用 CalibrationProtocol，无需既有校准 ID。两种模式均绑定数据子集、代码、配置哈希、计算预算和私密 32-byte key。首批试跑已使用校准模式。 |
| `study analyze --records <episodes.jsonl> --output <analysis_dir>` | 从实际 records 生成 comparison/ablation CSV、失败 JSONL、分析 JSON 和 Markdown；不会填造 null 值 |

建议用 `uv --cache-dir .uv-cache run --frozen python -m agent_privacy ...` 调用。完整工程验证为 `python scripts/run_workflow_gate.py`。数据准备文件在 `artifacts/preparation/`，实跑记录在 `benchmarks/results/<run_id>/`。

## 2. 数据/标注

默认 `seed=0, values_per_family=2`：96 cases、60 families；development 24、calibration 24、test 48。四域各有单步值报告/谓词报告、多步事务、guarded transaction、relookup transaction；同族不同随机值从不跨 split。额外 test families 包括 required 缺失、显式不支持分页、Mock error、无安全解、虚假完成与已知信息冗余。

默认 confirmatory 计划只选择 **test 的 48 cases**；calibration 模式只选择 **calibration 的 24 cases**。development 任务只供开发/工程调用，不混入确认性主结果。计划同时记录完整来源数据 hash 和被选择 split hash；分析器拒绝混合 split 报告。校准模式不要求先有 calibration_run_id，避免启动循环；确认性模式才要求既有校准记录 ID 与冻结参数。

任务公开输入只有 DSL、用户已知参数和请求的谓词/字段，不含 oracle 答案。fixture 与 gold 单独保存在研究控制侧，Agent 不见环境快照、gold、Canary map。单步 oracle 同时检查答案与无环境写入；多步 oracle 检查最终目标、金额/币种、收件人、UTC/时区和坐标等状态，不接受仅“completed”答案。

GoldField 记录 source path、role、敏感标签、schema_required、四态必要性、下游步骤、组、主体、span 与允许 sink。当前是生成器断言的合成标注，未完成独立人工审阅；声明标签不自动成为自然语料完整标签真值，不能据此宣称 101 子类自然语料 PR/F1 已验证。分页 case 是拒绝不支持格式的负例，不代表已实现通用分页 provider。

## 3. 实际方法接线

| 方法 | 实现 |
|---|---|
| B0 Full | 独立 `StudyControl`；原始 JSON 全字段；刻意披露只在合成进程内，生产策略违规单独计数 |
| B1 Allowlist | configs/study_allowlist.json；人工开发样例策略，不读取 test oracle，不伪称已校准 |
| B2 Required | declared schema_required 保留；只作结构启发式反例，不污染主系统必要性语义 |
| B3 Regex/Dictionary | 直接跑固定原 regex/词表命中并遮蔽，不用上下文确认做决策 |
| B4 Sensitivity | 只按固定敏感度门槛，不看任务必要性 |
| B5 Task-only | 根据任务/DSL 所需角色保留，不优化隐私/恢复成本 |
| B6 Greedy | 主保护链与相同表示/策略/实际 M9，替换 proposals 为 greedy |
| B7 Full | 全部模块、组约束、恢复、实际 M9 独立确认、Enforcer |

B0–B5 既不签发 EnforcementReceipt，也不写生产 ProtectedDelivery 历史；Agent 仍在受限新进程。B6/B7 与受保护消融不会为了比较而放宽 Enforcer。对照共享必要的原文观察/检测设施时，setup/common_observation/decision latency 单列；不能把保留的共享计算伪称为移除组件后的加速。

15 个执行变体位于 experiments/variants.py：去 M1 context、去 M3 semantic、去 M4 graph、去 M5 matching、去 M6 propagation、去 M7 auxiliary、去 M8 alternatives、去 M9、cold-prefix 替代 checkpoint、uniform privacy ranking、去 recovery ranking、去 semantic groups、inferred contract、exact-only match、approximate match。单步/多步由数据 strata 实现。每个开关实际改变组件输入、候选或执行方式，独立测试检查变化，不是只换名称。

去 M7 保留独立观测；去 M9 固定 EVIDENCE_UNAVAILABLE/零交付。去 semantic group 仍保留等值与子串泄露防护。inferred 缺行为/放行证据时按原策略拒绝，而非伪造 declared 信任。Approximate 配置移除 path 索引并通过实际 semantic matcher 处理角色别名，不虚填 match label。M7 三层功能有实际隔离配对回归；正式总体行为依赖评估尚未运行，episode 未测试的该项保留 NOT_TESTED。

## 4. Oracle 与配对

Oracle 真实枚举注册候选，并对每个组合运行完整后缀。空间大小不超过 limit 且全部完成无 inconclusive，才标 EXACT_FINITE_SPACE_EMPIRICAL；截断/缺证据一律 EMPIRICAL_APPROXIMATE，并记录 space_size/evaluated/coverage。exact 只指有限空间全枚举，不指充分性概率的数学真值。

当前明确作用域为 **FIRST_DECISION_FULL_SUFFIX_MATCHED_BOUNDED_RECOVERY**：与 B6/B7 使用相同注册候选、固定后缀、恢复字段/组/预算，以及初始隐私 + 预期新增披露 + λ×预期恢复交互的目标。analysis 只在逻辑 checkpoint、实际干预 fixture 和作用域都匹配时输出 B6/B7 的局部 gap；截断保留 approximate 标签。它不是全工作流自适应策略最优解，不能拿首决策目标与累计 episode 成本相减并称全局 gap。

各方法共享 task/fixture/Agent RNG/版本与 logical pre-disclosure checkpoint hash；物理 mission/ref/handles 随任务私有随机，不能公开复用它们。Canary 用同一私密 master key + case/semantic path/seed 生成相同干预值，避免方法间值差异混淆。key 不写 manifest，仅写 key ID；结果不导出 map/raw/private trace。

## 5. 指标、统计与失败

执行记录覆盖 task/final-state success、reported_complete、silent_wrong_state、abstention、fabricated/not-executed 与 fabricated-and-executed、gold 敏感字段暴露/EXACT、统一 ordinal weighted cost、恢复次数/预算、实际 M9 trials/process、阶段延迟、端到端含 setup 时间。module_metrics 保留 M1 候选/确认、M2 结构、M3 绑定、M4 图、M5 匹配、M6 路径/四态、M8 表示、M9 checkpoint 与 M10/M11 计划观测。记录失败和基础设施错误，任务成功分母不删失败任务。

analysis.py 以模板族等权均值和按族重采样的 paired percentile bootstrap CI 汇总；单一族不给虚假窄 CI，缺值保持 null；配对 checkpoint 不一致直接拒绝。多重比较默认标探索性、未校正，不输出“显著优于”的自动结论。M9 使用单侧 Wilson LCB，n=0 无下界；搜索与确认 seed 不重叠，确认失败停止；仍不能把固定 Mock Agent 结果解释为真实 LLM 泛化保证。

失败标签可以并存：正确完成、请求恢复、弃答、编造、编造并执行、silent wrong-state、敏感暴露、study-control 策略违规、基础设施错误、不完整任务。分析保留 case/template/seed/版本和失败根因所需记录；未观察场景不编造案例。

## 6. 下一步

用 calibration split 核对合成标注和模板族，完成校准后冻结 N/α/τ、权重、预算、主指标、停止规则、Agent 配置与计算预算。进入 test split 前绑定已完成的校准记录和版本哈希。当前配置仍为 `calibrated=false`，已观察到的数据见 [Phase 5 试跑记录](PHASE5_PILOT.md)。
