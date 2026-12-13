# Project Status

版本：`1.0.0-design.2`；快照日期：2026-11-17；总体：`DECISIONS_APPLIED_TO_BASELINE`。D-02/D-03 已批准，D-04 已纳入实施要求；本轮文档与接口更新完成后仍不启动运行时模块编码。

四维状态独立：DESIGNED 需要接口与边界定义；IMPLEMENTED 需要可执行模块及版本；TESTED 需要 unit + integration 的可复现记录；EXPERIMENTALLY_VALIDATED 需要对应实验数据与分析。设计草案不等于已批准设计，静态资料检查不等于模块测试。

| 模块 | DESIGNED | IMPLEMENTED | TESTED | EXPERIMENTALLY_VALIDATED | 当前证据 / 下一门禁 |
|---|---|---|---|---|---|
| M1 | D-02 六阶段已批准；D-04 候选/确认分离纳入基线；D-01 保守失败规则已定 | 仅源资产及新增组合配置；loader/validator/检测/消歧未实现 | 仅文档/配置/接口门禁；模块测试未运行 | 未开始 | pipeline_manifest；G-DOC-02/04；U-M1 / I01 / E-M1 |
| M2 | Tree+Flat/SecureRef 已冻结；模型草案已提交 | 未开始 | 未开始 | 未开始 | DATA_SCHEMA；U-M2 / I01 / E-M2 |
| M3 | 双模式/绑定草案已提交 | 未开始 | 未开始 | 未开始 | 接口矩阵；U-M3 / I02 / E-M3 |
| M4 | 离线异构图/版本草案已提交 | 未开始 | 未开始 | 未开始 | U-M4 / I03 / E-M4 |
| M5 | 在线匹配/冲突草案已提交 | 未开始 | 未开始 | 未开始 | U-M5 / I03 / E-M5 |
| M6 | Workflow-aware 必要性草案已提交 | 未开始 | 未开始 | 未开始 | U-M6 / I04 / E-M6 |
| M7 | 三层 Enhanced Canary 草案已提交 | 未开始 | 未开始 | 未开始 | U-M7 / I06 / E-M7 |
| M8 | 十种表示/组一致性草案已提交 | 未开始 | 未开始 | 未开始 | U-M8 / I04 / E-M8 |
| M9 | Sandbox+全状态 checkpoint 草案已提交 | 未开始 | 未开始 | 未开始 | U-M9 / I05 / E-M9 |
| M10 | 成本框架/校准草案已提交；权重待校准 | 未开始 | 未开始 | 未开始 | U-M10 / I04 / E-M10 |
| M11 | D-03 已批准；无证据/合成/实际 M9 来源与候选计划门禁已定义 | 未开始；Phase 3 可完成工程实现，Phase 4 才接实际充分性证据 | 仅接口模型回归；solver/Enforcer 测试未运行 | 未开始；Phase 5 单独验证 | G-DOC-03；U-M11 / I07 / E-M11 |
| Broker/Store/Adapter | 强制重建/隔离草案已提交 | 未开始 | 未开始 | 未开始 | U-Broker / I01/I07 / E-Broker |
| Recovery/Ledger | scope/幂等/累计预算草案已提交 | 未开始 | 未开始 | 未开始 | U-Recovery / I08 / E-Recovery |

## 阶段状态

| 里程碑 | 状态 | 说明 |
|---|---|---|
| 全部来源解压、读取、核对 | 完成 | 323 文件，哈希与内容审阅记录已保存 |
| 首轮计划与接口设计 | 已交付，保留 design.1 快照 | D-02/D-03 已批准；D-04 强制实施；不再重复请求裁决 |
| design.2 兼容修正 | 文档/配置/接口已更新 | 变更清单 BASELINE_CHANGELOG；门禁结果 BASELINE_GATE_RESULTS；不等于模块实现 |
| Phase 0 | 未开始 | 本轮按用户要求只更新文档/接口；G-DOC 通过不等于 G0；后续工程批次从 Phase 0 开始 |
| Phase 1–5 | 未开始 | 无实现/测试/实验结果 |

## 后续更新的最少记录

每个模块维护 `design_revision / implementation_revision / unit_run / integration_run / security_run / experiment_run / dataset_split_hash / config_hash / environment_lock_hash / unresolved_issues / updated_at`；无证据字段显式 null。仅代码落地不升级 TESTED，仅测试通过不升级 EXPERIMENTALLY_VALIDATED。后续若有部分实验，记录覆盖范围、失败和缺项，不用单个完成勾选掩盖。

design.2 新增 M11 分层追踪：`engineering_implemented / solver_logic_tested / actual_m9_evidence_integrated / full_decision_chain_tested / experimentally_validated`。前两项可在 Phase 3 完成，实际证据及完整链路在 Phase 4，实验验证在 Phase 5；当前五项均为 false。
