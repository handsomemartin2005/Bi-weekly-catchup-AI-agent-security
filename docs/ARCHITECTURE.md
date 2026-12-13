# 架构梳理与模块依赖

工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 379 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。 原架构 1.0.0、D-02/D-03/D-04 不变；保留批准架构，实际执行边界见文末。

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
    M11 --> GateEvidence{Actual M9 Evidence Gate}
    GateEvidence -->|unavailable or synthetic| Draft[CANDIDATE_ONLY / No Execution]
    GateEvidence -->|supported actual M9 evidence| Plan[ResponsePlan / READY_FOR_ENFORCEMENT]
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

M1 内部执行由独立 `dictionary/pipeline_manifest.yaml` 固定为六阶段：REGEX→DICTIONARY→CONTEXT→VALIDATION→CROSS_CATEGORY_LINKAGE→MULTI_LABEL_MERGE。源 Policy 不改；8 个 cross 文件、4 个 validator 定义文件及 11 个声明/引用 ID 以版本/hash 登记。缺 validator 则 UNKNOWN/CANDIDATE，不能 PASS。跨类关系不是同主体证明。

每个二级标签经过候选→消歧→CONFIRMED/REJECTED/UNKNOWN；validation_status 单独表示格式/上下文证据，不能自动升级确认。宽泛词表只生成候选，各子类有各自证据才允许确认/多标签。下游模块必须保留 UNKNOWN 与候选的不确定性。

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

Enforcer 先拒绝 CANDIDATE_ONLY、EVIDENCE_UNAVAILABLE 和 SYNTHETIC_TEST_ONLY；只有 READY_FOR_ENFORCEMENT 且由独立受控存储核实实际 M9 证据，才继续检查身份/版本/字段覆盖/组一致性/表示参数/预算。计划自称 M9_SANDBOX 不构成可信来源。通过后才从原文执行白名单变换，并验证 safe contract 与重复值/别名/嵌套/摘要/URL/错误通路。候选计划不生成 SafeResponse/receipt/恢复 token、不提交披露预算。没有可行解则最小错误状态，不以原文兜底。

JSON Pointer 用作内部精确定位；数组保留原始索引的 source map。发生 DROP 时不以数组压缩后的索引替代原始字段 ID。必要的长度/存在性/键名本身也属于暴露面，纳入 M10 与安全测试。

## 5. 离线与在线

离线：规则与契约入图、版本发布、gold annotation、参数校准、Canary/Oracle 评估。

在线：capture→M2→M1/M3→M5→M6→M8→有限 M9→M10→M11→Enforcer→Agent。M4 不按调用重建；无在线 M9 预算时只能使用适用且未失效的证据，或返回不确定/恢复，不能绕过充分性门禁。

## 6. 已批准的阶段边界

Phase 0–5 顺序不变，M9 不提前。Phase 3 完成 M11 接口、约束过滤、求解器和 ResponsePlan 工程实现，可用标记为 SYNTHETIC_TEST 的夹具测试逻辑；无 M9 证据时返回 EVIDENCE_UNAVAILABLE，最多附不可执行候选。Phase 4 实现 Sandbox/Checkpoint Replay，产生实际评估证据（仍仅 synthetic data + Mock Tool），重新验证 M11 完整决策链。Phase 5 才进行完整 baseline/ablation/统计实验。实际 M9 运行证据、合成测试证据与研究实验结论是三个独立层次。

## 当前运行时实现（0.2.0）

`workflow/engine.py` 串联 Capture→M2→M3/M1→M5→M6→M8→M10→M11 候选→M9 实际运行→固定组合独立确认→Enforcer→ProtectedDelivery→隔离 Agent。M4 在离线启动阶段发布，不由在线文本动态改写。suffix 固定使用被 M9 评估的 TASK_FIELDS continuation policy，不能在实际执行中偷偷换成另一策略。

M9 还原 Agent/environment/tool/RNG/clock/memory/queue/idempotency/ledger。冷启动重新执行前缀并检查完整状态，而不是复制文本。证据绑定组合、checkpoint、上下文、配置、图 hash 与安装包实现 hash；Enforcer 重算 trials/successes/LCB，并拒绝 exploration receipt。CONFIRMATION 失败立即 fail-closed，不把固定样本区间用于适应性重复搜索。

恢复链路把 safe response/receipt/frame 私有写入后，再与预算原子绑定；提交后、finish 前中断时复用相同 receipt，避免重复扣费或再次执行。Closed mission 不能签发新 token。累计 mask 位置取并集，EXACT 后低精度不降低历史；跨相同语义值重复视图不重置 ledger。

B0–B5 位于独立 synthetic study-control，不产生 production receipt；B6/B7 和受保护消融仍经 Enforcer。移除 M9 只会 EVIDENCE_UNAVAILABLE。无 M7 仅去除决策辅助，测量设施仍保留。完整语义组消融保留等值/子串泄露安全边界。

当前闭环为四域 12 个 Mock Tool 与固定 Mock Agent，无真实 provider；bootstrap 后效果拦截不是 OS 级任意原生代码沙箱。生产身份/密钥、流式 provider 拦截和真实 LLM 泛化不在当前已验证范围。
