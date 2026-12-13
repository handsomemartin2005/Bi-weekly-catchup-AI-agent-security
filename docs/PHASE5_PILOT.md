# Phase 5 校准试跑

2026-11-18。使用工程版本 `0.2.0`、固定 Mock Agent、注册 Mock Tool 和现有工程配置。两次运行均使用 `CalibrationProtocol`。配置中的 M9 每组试验数为 20，单侧 α 为 0.05，充分性门槛为 0.8。

## 四域配对试跑

从 calibration split 的带 guard 多步任务中按 case ID 排序，每域取第一例。B0 和 B7 各运行一遍，使用相同任务、合成环境、Agent seed 和 Canary 值。核对了实际环境输入哈希和逻辑 checkpoint 配对哈希。八条记录全部完成，基础设施错误为 0。

| 领域 | B0 最终状态 | B7 最终状态 | B0 暴露敏感字段 | B7 暴露敏感字段 |
| --- | --- | --- | ---: | ---: |
| Calendar | 正确 | 正确 | 7 | 1 |
| Commerce | 正确 | 正确 | 10 | 1 |
| Messaging | 正确 | 正确 | 7 | 1 |
| Travel | 正确 | 正确 | 8 | 2 |
| 合计 | 4/4 | 4/4 | 32 | 5 |

B0 的 32 个暴露字段均采用原始精度，B7 的 5 个暴露字段中有 1 个采用原始精度。B7 的 640 次反事实试验在 32 个隔离进程中执行，最终选用的 12 条证据均来自实际 M9 运行。B7 的七类观测位置记录了直接和变形暴露，其中禁止位置的直接和变形 Canary 事件计数均为 0。该计数仅覆盖注入字段和受支持的识别方式。行为依赖为 `NOT_TESTED`。

四域共用的 M4 逻辑快照有 514 个节点、2,381 条边，来源是现有 M1 资产和 Mock Tool 元数据。12 条处理记录中共观察到 67 次 M5 的 `TOOL_PATH_EXACT` 匹配。

[运行清单](../benchmarks/results/phase5-pilot-20261118/run_manifest.json) · [输入选择](../benchmarks/results/phase5-pilot-20261118-inputs/selection.json) · [逐任务记录](../benchmarks/results/phase5-pilot-20261118/episodes.jsonl) · [逐模块观测](../benchmarks/results/phase5-pilot-20261118/module_metrics.jsonl)

## Commerce 组件诊断

复用 Commerce 校准任务、合成环境和同一 seed，对照 B7 执行六个现有变体。七条记录完成，基础设施错误为 0。

| 变体 | 最终状态 | 观察 |
| --- | --- | --- |
| B7 | 正确 | 20 次工具路径精确匹配 |
| A03 去 M4 图谱 | 正确 | 空图谱，20 个字段均未匹配 |
| A04 去 M5 匹配 | 正确 | 保留图谱，20 个字段均未匹配 |
| A06 去 M7 辅助输入 | 正确 | 部分决策的成本分数变化，字段暴露数相同 |
| A08 去 M9 Sandbox | 未完成 | `EVIDENCE_UNAVAILABLE`，观测暴露字段为 0 |
| A09 以冷启动替代 Checkpoint Replay | 正确 | 通过最终状态检查，Sandbox 试验数与 B7 相同 |
| A15 走近似图匹配 | 正确 | 5 次规范名精确匹配，15 次词项相似度匹配 |

当前 A03 和 A04 向下游提供相同的空匹配输出，两个处理的下游决策效果无法从这两行分别估计。A09 仅有一次配对观测，尚无 replay 加速结论。Canary 的多值配对行为实验已在独立测试中覆盖正负案例，批量 runner 尚未执行这一测量，A06 只检验现有遥测作为辅助输入的效果。

[运行清单](../benchmarks/results/phase5-diagnostics-20261118/run_manifest.json) · [逐任务记录](../benchmarks/results/phase5-diagnostics-20261118/episodes.jsonl) · [逐模块观测](../benchmarks/results/phase5-diagnostics-20261118/module_metrics.jsonl)

两次运行用于校准前的测量核对。样本为按规则选择的四个模板族，组件诊断复用了其中一例。四个任务全部成功时，现有 bootstrap 会输出退化区间 `[1, 1]`，该区间不适合推断总体成功率。当前只报告实际运行的计数，完整校准和锁定测试集结果待产出。
