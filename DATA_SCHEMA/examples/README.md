# 仅用于契约形状的合成示例

版本 `1.0.0-design.2`。本目录 JSON 是接口设计形状示例，**不是实验数据、运行日志、合法授权或可直接交付 Agent 的真实计划**。业务示例的 UUID、数值、token 和 `sr_A…` 为人工占位，不对应真实存储或充分性证据。`PipelineManifest.json` 是独立组合配置的镜像，源文件版本/哈希为实际核对值，不含 validator 可执行实现。

NormalizedResponse 是单个根字符串字段示例；ResponsePlan 是 EVIDENCE_UNAVAILABLE/CANDIDATE_ONLY；ResponsePlanSyntheticTestOnly 明确为合成夹具、仍不可执行；OptimizationResult 展示无证据结果。DetectionCandidateUnknown 展示原 CONTEXT_CONFIRMED 不会自动变成最终 CONFIRMED。SafeResponse 仅展示 wire 形状；RequestMoreRequest 展示 ID 请求；ExperimentEpisode 仍 NOT_RUN。所有 M11 示例均不具有自动放行资格。

业务入口示例通过根 JSON Schema；DetectionCandidateUnknown 通过 `$defs/DetectionRecord` 单独校验。相应 Pydantic 局部约束也单独检查。没有进行实际 Broker、授权、预算、跨对象一致性、M9 运行或无泄露验证；禁止计入实验样本或模块状态。design.1 示例保存在历史 snapshot，不自动升级为可执行计划。
