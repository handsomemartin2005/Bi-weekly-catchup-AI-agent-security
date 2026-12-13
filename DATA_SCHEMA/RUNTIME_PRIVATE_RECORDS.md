# 私有运行时记录与独立核验

工程 `0.2.0`；核心接口 `1.0.0-design.2` 不变。以下记录存于经授权/认证加密的 Store/ledger 内，均不是 Agent-facing payload。

| 记录 | 绑定与核验 |
|---|---|
| sufficiency-receipt-v1 | 真实 Sandbox producer；核心 SufficiencyEvidence；checkpoint/combination/frame/content hash；实现源码 hash；alpha/threshold/seeds；EXPLORATION 或 CONFIRMATION；observations_hash、core_runs_ref；恢复统计 |
| 私有 observations | 每 seed 的实际 actions、最终环境、oracle flags、Agent state、7-sink trace；批次绑定 checkpoint_id/combination_id；不作为普通日志导出 |
| CheckpointManifest | Agent/environment/tool/RNG/clock/memory/queue/idempotency/disclosure-ledger 分组件 refs + 前缀事件、初始 seed、fixture、config、虚拟时钟；restore 后重算整体 hash |
| Enforcer prepared response | safe response + source map 私有 ref；receipt 的全部字段；恢复时额外保存 public frame。均在预算提交前写成功，但没有 ledger receipt 认证就不能交付 |
| Ledger committed receipt | 以 mission 认证加密保存 receipt 精确 JSON、plan/revision、累计精度/成本、reservations、单次 nonce 和 request signature/result_ref；提交原子化 |
| Runtime validator registry | configs/validator_registry.json 登记 11 ID、原定义 version/hash/null、实现 version/hash、资源可用性；仅白名单 handlers 执行，不动态加载 Python 名称 |

EvidenceAuthority 不信任 plan 的 READY/M9 字符串：核实 metadata producer、完整组合、当前上下文/代码、frame、seed/n/k、原观测 hash、重算 LCB，且只接受独立 CONFIRMATION。Optimizer 不能复制 EVIDENCE 再以自身 producer 授权。ProtectedDelivery 还要核对 ledger 中已提交的完整 receipt，修改 receipt_id、ref 或 revision 均拒绝。

Recovery 的 PLAN_COMMITTED 和 COMMITTED 都绑定预先写成功的交付记录。提交后、finish_request 前中断，重试返回同一记录/receipt；没有再次重建、重复扣费或执行副作用。私有写失败不会提交预算。组件持久重开需外部提供原 Services/key，默认 Engine 临时 key 不承担服务级重启密钥管理。

StudyCase/GoldField/FrozenProtocol/CalibrationProtocol 使用独立 experiment.schema.json。校准协议明确 thresholds_frozen=false、既有校准 ID=null，只能选择 calibration split；确认性协议要求冻结与校准 ID，只能选择 test。普通 study results 是这些任务/计划的去敏统计视图，不伪造核心 ExperimentEpisode 所需 SecureRef。核心 ExperimentEpisode 可用于受控 Store 内部归档，但当前磁盘结果接口不会把文件路径伪装成 SecureRef。
