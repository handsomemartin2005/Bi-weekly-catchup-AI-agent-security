# Workflow 工程变更记录

版本 `0.2.0`；日期 2026-11-18；核心接口 `1.0.0-design.2`。原因：执行持久目标“workflow 构建完成，做到跑实验的前一步”。最终回归计数以 artifacts/workflow/gate.json 为准。

| 范围 | 原因/实现 | 影响与回归 |
|---|---|---|
| broker/common/normalization | AES-GCM Store、mission/purpose ACL/TTL、原文幂等、Tree/Flat/SecureRef、JSON/XML/TEXT 与随机持久 ID | test_private_store、m2、phase1_boundary；无 raw fallback |
| detection + configs/disambiguation/validator_registry | 真实六阶段、101 子类候选路径、确定性 validators 与资源 UNKNOWN；源资产不改 | 原 6 例 exact labels、宽泛词表/共现/Unicode、全部 validator 与 manifest hash |
| tool_contracts | 核心 schema/OpenAPI nullable/local ref、declared/inferred/binding/safe projection | M3 正负例；Required≠Necessary；unsupported fail-closed |
| graph | 离线 metadata/provenance/发布回滚、在线多级匹配与冲突保留 | M4/M5 独立+集成；逻辑/物理 hash 分开 |
| necessity/representations/privacy_cost/optimizer | Workflow-aware 证据路径、10 种变换、组/等值保护、成本与 greedy/beam/bounded exact | G3 310 项；合成证据永不放行；权重仍未校准 |
| workflow + sandbox | 四域 12 个 Mock Tool、隔离 Agent、完整 checkpoint、真实冷前缀重放、最终状态 oracle | 四域 3-step + 单步 query；无真实服务/任意动态插件 |
| M9 evidence | 组合/上下文/实现 hash、实际观测 n/k/LCB；独立探索/确认 | producer/hash/假证据/探索 receipt 拒绝；确认失败停止 |
| 可复现性/成本口径 | 语义路径/表示参数稳定决胜，随机私有 ID 不影响同分排序；总 M9 trials 包含全部探索/确认，缓存不虚增 | 跨独立 registry 的语义顺序回归；selected_confirmation_trials 与总试验数分列 |
| Enhanced Canary | Direct/多种变形/真实配对多值行为依赖、7 sinks、私密 map、跨方法同值干预 | M7 独立/集成；未知变换保留 uncertainty，阴性非无泄露证明 |
| Recovery/Ledger/Adapter | 累计 mask/精度、原子预算/nonce、预写交付与 commit 绑定、已提交 receipt 唯一交付口 | 并发/TTL/scope、EXACT 历史、提交后中断重试、零双扣、私有写失败零扣费、伪 receipt |
| experiments/ + study CLI | 96 case/60 family 生成器、B0–B7、15 变体、明确有限空间 Oracle、paired 分析与失败记录 | preparation 单元/集成；默认不执行、缺冻结协议拒绝；未运行正式矩阵 |
| 实验边界复核 | CalibrationProtocol 与 FrozenProtocol 分开，校准只读 calibration、确认性只读 test；混合 split 报告拒绝；Oracle 对齐 B6/B7 有界恢复与局部目标 | 数据模式/协议正反例、混合报告拒绝、实际 Oracle 回收反事实、局部 gap 上下文/作用域核验 |
| schema | 核心 design.2 原样；独立 experiment bundle 与私有记录说明 | 原 Schema parity；StudyCase/Protocol 严格验证 |
| pyproject/uv.lock/CI/gates | 0.2.0、精确 cryptography/defusedxml/tzdata、完整 gate、第二环境 wheel | frozen offline lock、按 hash 安装、工作区外 protected workflow；远程 CI 未运行 |
| README/计划/接口/架构/威胁/测试/状态 | 纠正旧 Phase 0 当前状态，四维模块记账 | update_workflow_docs.py 只接受成功完整门禁；MODULE_STATUS experiment=false |

开发中观察并修复的工程失败包括 Wilson k=0 浮点下界微负（clamp 到 [0,1]）、低精度视图在 EXACT 后浮点微量重复计费（按累计精度不变计零增量）、提交/finish 间缺持久结果绑定，以及探索与确认未独立。测试正在运行时编辑包导致源码 hash 不匹配会正确拒绝证据；最终门禁要求固定代码快照，不能用该跨版本失败推导方法效果。上述是工程缺陷/回归记录，不是正式实验失败比例或研究结论。

原始 ZIP/323 来源文件、DETECTION_POLICY、C1–C9/101 子类、原 6 例 expected 和 OLD 均未修改。未接受/拒绝历史证据以伪造阶段结论；G3 与 G4 分别保留。
