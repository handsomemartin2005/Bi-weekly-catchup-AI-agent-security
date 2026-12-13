# 仅用于契约形状的合成示例

本目录 JSON 是 Schema 设计正例，**不是实验数据、运行日志、合法授权或可直接交付 Agent 的真实计划**。所有 UUID、数值、版本名、token 和 `sr_A…` 都是人工构造占位；SecureRef 不对应真实存储对象，不能用作权限或充分性证据。

NormalizedResponse 是单个根字符串字段的结构示例；ResponsePlan 展示必填字段及 tagged 变换参数；SafeResponse 展示独立 payload contract 的 wire envelope；RequestMoreRequest 展示精确 ID 请求；ExperimentEpisode 标记 NOT_RUN 且没有正确性/指标/trace 结果。

五份示例分别通过相应 Pydantic 模型及根 JSON Schema 的形状校验。除了显式检查的局部 validator，没有通过 Broker、授权、预算、跨对象一致性、充分性或无泄露验证。禁止将这些示例计入实验、测试集规模或模块状态。
