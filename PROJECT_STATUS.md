# Project Status

工程 `0.2.0`，接口 `1.0.0-design.2`，更新于 2026-11-18。工程门禁通过，379 项测试全部通过。Phase 5 已完成首批校准试跑，锁定测试集尚未执行。[工程门禁](artifacts/workflow/gate.json) · [试跑记录](benchmarks/results/phase5-pilot-20261118/run_manifest.json)

首批试跑从校准集选四个领域各一个带 guard 的多步任务，每个任务配对运行 B0 和 B7。八个任务运行均通过最终状态 oracle，基础设施错误为 0。B7 共执行 640 次 M9 反事实试验。全部运行使用合成数据和本地 Mock Tool。[试跑对比](benchmarks/results/phase5-pilot-20261118/comparison.csv)

设计、实现、测试和实验验证分别记账。下表 `TESTED_LOCAL` 的范围是封闭 Mock 工作流和本地环境，实验验证列记录各模块的确认性实验。权重和阈值仍使用工程默认值，`calibrated=false`。

| 模块 | 设计 | 实现 | 独立/集成测试 | 实验验证 | 证据/边界 |
|---|---|---|---|---|---|
| M1 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/detection/detector.py；detection/validators.py`；`test_m1_detection.py；test_phase1_boundary.py`；六阶段、101 候选路径；缺 ICD 代码表保持 UNKNOWN |
| M2 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/normalization/normalizer.py`；`test_m2_normalization.py；test_phase1_boundary.py`；JSON/XML/TEXT、实例 ID、Tree/Registry/offset；E2E 使用 JSON |
| M3 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/tool_contracts/contracts.py`；`test_m3_contracts.py；test_phase1_boundary.py`；declared/inferred；unsupported fail-closed；required 不等于必要 |
| M4 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/graph/knowledge.py`；`test_m4_graph.py；test_m5_matching.py`；离线 provenance、逻辑/物理 hash、发布/回滚 |
| M5 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/graph/matching.py`；`test_m5_matching.py；test_phase3_pipeline.py`；分层匹配、冲突/未知保留 |
| M6 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/necessity/analysis.py`；`test_m6_necessity.py；test_phase3_pipeline.py`；Field→Fact→Parameter→Condition；可信完整排除证明 |
| M7 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/canary/telemetry.py`；`test_m7_canary.py；test_canary_workflow.py`；Direct/Transformed/配对多值行为依赖、7 sinks |
| M8 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/representations/library.py`；`test_m8_representations.py；test_phase3_pipeline.py`；10 种真实变换、原子语义/等值组、purpose-bound handles |
| M9 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/sandbox/`；`test_m9_replay.py；test_complete_workflows.py`；实际新进程、完整状态 replay、独立确认、最终状态 oracle |
| M10 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/privacy_cost/model.py`；`test_m10_costs.py；test_phase3_pipeline.py`；非负/单调、group/linkability、未校准 ordinal cost |
| M11 | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/optimizer/solver.py`；`test_m11_solver.py；test_complete_workflows.py`；greedy/beam/bounded exact；无证据禁止放行 |
| Broker/Store/Adapter | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/broker/`；`test_private_store.py；test_complete_workflows.py`；独立核验、重新变换、已提交 receipt 唯一出口；另有 test_evidence_authority 安全回归 |
| Recovery/Ledger | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/broker/recovery.py`；`test_recovery_ledger.py；test_complete_workflows.py`；原子预算/累计精度、nonce/scope、提交后中断幂等恢复 |

## 阶段与证据

| 阶段 | 状态 | 证据 |
|---|---|---|
| 来源/审阅 | 完整 323 文件，404,948 bytes；原文不变 | docs/SOURCE_MANIFEST.json；configs/source_lock.json |
| Phase 0 | G0_PASS（历史） | artifacts/phase0/gate.json |
| Phase 1 | G1_PASS_LOCAL_BOUNDARY | artifacts/workflow/g1-tests.xml，280 项 |
| Phase 2 | G2_PASS | artifacts/workflow/g2-tests.xml，8 项 |
| Phase 3 | G3_PASS_ENGINEERING_ONLY | artifacts/workflow/g3-tests.xml，310 项；当时无实际 M9 |
| Phase 4 | G4_PASS_LOCAL_CLOSED_MOCK | artifacts/workflow/gate.json；379 项全量回归；四域实际工作流 |
| 实验准备 | ENGINEERING_READY | artifacts/preparation/tasks.manifest.json；execution_plan.json；dry-run |
| Phase 5 校准试跑 | **COMPLETED** | 8 条四域任务记录和 7 条单任务组件诊断，见 [Phase 5 试跑记录](docs/PHASE5_PILOT.md) |
| Phase 5 确认性实验 | **NOT_RUN** | 完整校准与协议冻结待完成 |

M11 分层状态：engineering_implemented=true；solver_logic_tested=true；actual_m9_evidence_integrated=true；full_decision_chain_tested=true；experimentally_validated=false。探索/确认 seed 不重叠；确认失败不继续用同一确认集搜索。有限样本 LCB 是当前合成上下文证据，不是部署普遍保证。

## 下一步与限制

下一步是在校准协议下固定 N/α/τ、权重、预算、主指标、数据划分、Agent 与计算预算，然后才显式执行正式矩阵。冻结协议绑定 dataset/code/config hash；本轮未伪填已校准或已批准状态。B0–B5 仅隔离 study-control；无 M9 消融只能拒绝。Oracle 的 exact 仅指有限候选全枚举下的经验充分性，截断一律 approximate，且只评价首决策的完整后缀，不宣称全工作流最优。

本地 Windows/CPython 3.11.9 已验证；远程 CI、真实 LLM/Provider、多租户/任意插件、OS 级恶意原生隔离、生产密钥生命周期未验证。服务级重启需外部提供原 Services/key；目前 Engine 面向单个合成 episode，ledger/Store 组件可在相同受信身份下重开。ICD 无代码表，保持 UNAVAILABLE。无虚构实验 PR/F1、提升幅度或显著性。
