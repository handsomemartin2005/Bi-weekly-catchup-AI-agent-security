# Project Status

快照日期：2026-11-17；总体：`DESIGN_SUBMITTED`；当前无运行时实现。

四维状态独立：DESIGNED 需要接口与边界定义；IMPLEMENTED 需要可执行模块及版本；TESTED 需要 unit + integration 的可复现记录；EXPERIMENTALLY_VALIDATED 需要对应实验数据与分析。设计草案不等于已批准设计，静态资料检查不等于模块测试。

| 模块 | DESIGNED | IMPLEMENTED | TESTED | EXPERIMENTALLY_VALIDATED | 当前证据 / 下一门禁 |
|---|---|---|---|---|---|
| M1 | 基线已有；接入草案已提交，D-01/02/04 待决 | 仅有源规则资产；检测器未实现 | 未运行；已完成源文件静态核对 | 未开始 | INTAKE_REPORT；U-M1 / I01 / E-M1 |
| M2 | Tree+Flat/SecureRef 已冻结；模型草案已提交 | 未开始 | 未开始 | 未开始 | DATA_SCHEMA；U-M2 / I01 / E-M2 |
| M3 | 双模式/绑定草案已提交 | 未开始 | 未开始 | 未开始 | 接口矩阵；U-M3 / I02 / E-M3 |
| M4 | 离线异构图/版本草案已提交 | 未开始 | 未开始 | 未开始 | U-M4 / I03 / E-M4 |
| M5 | 在线匹配/冲突草案已提交 | 未开始 | 未开始 | 未开始 | U-M5 / I03 / E-M5 |
| M6 | Workflow-aware 必要性草案已提交 | 未开始 | 未开始 | 未开始 | U-M6 / I04 / E-M6 |
| M7 | 三层 Enhanced Canary 草案已提交 | 未开始 | 未开始 | 未开始 | U-M7 / I06 / E-M7 |
| M8 | 十种表示/组一致性草案已提交 | 未开始 | 未开始 | 未开始 | U-M8 / I04 / E-M8 |
| M9 | Sandbox+全状态 checkpoint 草案已提交 | 未开始 | 未开始 | 未开始 | U-M9 / I05 / E-M9 |
| M10 | 成本框架/校准草案已提交；权重待校准 | 未开始 | 未开始 | 未开始 | U-M10 / I04 / E-M10 |
| M11 | 求解/计划/证据门禁草案已提交；D-03 待决 | 未开始 | 未开始 | 未开始 | U-M11 / I07 / E-M11 |
| Broker/Store/Adapter | 强制重建/隔离草案已提交 | 未开始 | 未开始 | 未开始 | U-Broker / I01/I07 / E-Broker |
| Recovery/Ledger | scope/幂等/累计预算草案已提交 | 未开始 | 未开始 | 未开始 | U-Recovery / I08 / E-Recovery |

## 阶段状态

| 里程碑 | 状态 | 说明 |
|---|---|---|
| 全部来源解压、读取、核对 | 完成 | 323 文件，哈希与内容审阅记录已保存 |
| 先提交计划与接口设计 | 已提交草案 | 以本文与设计文件为可评审结果；待决问题已显式标记 |
| Phase 0 | 未开始 | 本轮草案 Schema 静态检查不能冒充 G0 |
| Phase 1–5 | 未开始 | 无实现/测试/实验结果 |

## 后续更新的最少记录

每个模块维护 `design_revision / implementation_revision / unit_run / integration_run / security_run / experiment_run / dataset_split_hash / config_hash / environment_lock_hash / unresolved_issues / updated_at`；无证据字段显式 null。仅代码落地不升级 TESTED，仅测试通过不升级 EXPERIMENTALLY_VALIDATED。后续若有部分实验，记录覆盖范围、失败和缺项，不用单个完成勾选掩盖。
