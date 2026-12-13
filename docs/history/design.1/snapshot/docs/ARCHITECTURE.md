# 架构梳理与模块依赖

状态：设计草案；基线版本 1.0.0；日期 2026-11-17。

## 1. 系统边界

保护目标是 Tool → Agent 的响应，而非 token 压缩。完整响应先进入可信 Broker 隔离区；优化器给出有限表示的选择计划，Broker 独立验证并从不可变原文重建唯一可注入上下文的 safe_response。M4 离线发布；M7 是测量设施；M9 同时承担离线校准与有预算的在线评估。

## 2. 模块依赖图

```mermaid
flowchart TB
  Agent[Agent / Planner] --> Gate[Broker protected-tool gate]
  Gate --> Executor[Mock Tool Executor]
  Executor --> Capture[Capture / Quarantine]
  subgraph Trusted[Trusted Broker Boundary]
    Capture --> Store[Immutable Secure Store]
    Store --> M2[M2 Tree + Flat Registry]
    M2 --> M1[M1 C1-C9 Detection]
    M2 --> M3[M3 Schema / Contract / Binding]
    M1 --> M4[M4 Offline Versioned Graph]
    M3 --> M4
    M1 --> M5[M5 Online Graph Matching]
    M3 --> M5
    M4 --> M5
    M5 --> M6[M6 Workflow Necessity]
    Task[Task / Workflow / Known State] --> M6
    M6 --> M8[M8 Representation Candidates]
    M3 --> M8
    M8 --> M9[M9 Sandbox + Checkpoint Replay]
    M9 --> M10[M10 Privacy / Recovery Cost]
    M8 --> M10
    M6 --> M11[M11 Constrained Optimizer]
    M8 --> M11
    M9 --> M11
    M10 --> M11
    M11 --> Plan[ResponsePlan]
    Plan --> Enforce[Broker Validation / Reconstruction]
    Store --> Enforce
    M7[M7 Enhanced Canary Telemetry] -. auxiliary evidence .-> M6
    M7 -. propagation features .-> M10
    M9 -. isolated paired trials .-> M7
    Enforce --> Safe[SafeResponse]
    Recovery[request_more / auth / budget ledger] --> M6
  end
  Safe --> Agent
  Agent --> Recovery
  Hooks[Context / Tool Args / Memory / Handoff / Output / State / Logs Hooks] --> M7
```

实线表示数据/结果依赖；虚线为带版本和运行作用域的辅助证据。M6↔M7 反馈只使用已完成的前序/配对运行，不能同一调用内递归等待。Canary mapping 仅限 evaluator/generator/detector，M6/M10/M11 只收到去 mapping 的 telemetry，不得据 Canary 阴性删除。

## 3. 控制流及数据所有权

| 区域 | 可持有 | 不得流出 |
|---|---|---|
| Secure Store / Quarantine | 原始唯一副本、版本化规范副本、完整性信息、受限映射 | 原文、密钥、裸引用、未许可元数据不得写普通日志 |
| M1–M11 可信运行时 | 授权临时解引用、字段 ID、版本、证据 | 优化器自由文本不得直接注入 Agent |
| M7 evaluator | 合成 canary mapping 与 trace 的受控引用 | Agent/optimizer 不获得 canary_id/mapping；只见合成业务值 |
| M9 branch | 分支环境、受控 safe response、Mock 状态、独立随机源 | 无真实外部写入/网络副作用；分支状态不得串扰 |
| Agent-facing adapter | Enforcer 产出的 payload、受限恢复 token、最少必要状态 | 原始 store 引用、source_map、内部证据、完整错误和调试信息 |

在 MVP 中本机受信进程/存储是 TCB，不宣称对同机管理员或进程内任意恶意 Python 插件隔离。Agent runner 与不可信工具不授予 Store 对象或原始响应文件访问权。OS/container/process 的实现与验证属于 Phase 1/4，不以 Python 类型注解代替隔离。

## 4. 重建与异常路径

Enforcer 检查身份/版本/字段覆盖/组一致性/表示参数/预算/证据，读取可信原文执行白名单变换，再验证 safe contract 和重复值/别名/嵌套/摘要/URL/错误通路。未知或冲突不意味着默认 EXACT 或 DROP：可返回 WITHHELD / INCONCLUSIVE / 受限恢复。没有可行解则最小错误状态；不会以原始响应作为兜底。

JSON Pointer 用作内部精确定位；数组保留原始索引的 source map。发生 DROP 时不以数组压缩后的索引替代原始字段 ID。必要的长度/存在性/键名本身也属于暴露面，纳入 M10 与安全测试。

## 5. 离线与在线

离线：规则与契约入图、版本发布、gold annotation、参数校准、Canary/Oracle 评估。

在线：capture→M2→M1/M3→M5→M6→M8→有限 M9→M10→M11→Enforcer→Agent。M4 不按调用重建；无在线 M9 预算时只能使用适用且未失效的证据，或返回不确定/恢复，不能绕过充分性门禁。
