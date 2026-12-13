# 工作流交付与工程验证

工程 `0.2.0`；接口 `1.0.0-design.2`；日期 2026-11-18。当前工程门禁结果以 `artifacts/workflow/gate.json` 为权威；逐模块状态为 `MODULE_STATUS.json` / `../PROJECT_STATUS.md`。用户目标的停止边界是正式实验前。

## 已实现路径

真实 Mock Tool→Capture/Store→M2→M3/M1→M5→M6→M8→M10→M11 候选→M9 隔离反事实→固定组合独立确认→Enforcer 重建→ledger 原子提交→ProtectedDelivery→隔离 Agent。M4 离线版本化发布；M7 记录七类 sink 并提供三层测量；request_more 重新走同一保护链。

Commerce/Calendar/Messaging/Travel 各有真实三步 Mock 事务和最终状态 oracle；单步报告 oracle 同时检查答案和无写入。M9 从完整状态 checkpoint 分叉，或冷启动重新执行前缀；不会把文本相同当作状态正确。无 M9、合成测试证据、低 LCB、假 producer、代码/上下文变化均不能放行。四域 CLI 与干净 wheel 在工作区外的 Commerce smoke 都是工程验证。

M1 原始规则/测试预期保持不变。新增配置只组合执行、消歧和登记运行时实现。M6 仍检查未来依赖与可信 known facts；Schema Required 从不直接赋任务必要性。表示只通过有限白名单变换，原文失败不回退。

## 实验准备

见 EXPERIMENT_READINESS.md。默认 96 合成任务/60 模板族，B0–B7、全部声明消融/来源/匹配变体、有限空间 empirical Oracle 和结果分析均有原生代码。确认性计划只含 48 test cases，校准计划只含 24 calibration cases；混合 split 分析拒绝。默认 dry-run 不执行 Agent、不创建正式结果。CalibrationProtocol 允许在没有先前校准 ID 时启动未来校准；FrozenProtocol 用于之后的确认性 test，均绑定数据/代码/配置与预算；当前均未执行。

## 复现

```powershell
uv --cache-dir .uv-cache sync --frozen --all-groups
uv --cache-dir .uv-cache run --frozen python scripts/run_workflow_gate.py
uv --cache-dir .uv-cache run --frozen python scripts/update_workflow_docs.py
```

gate 运行全量 pytest、source/schema、四域 CLI、数据/计划 dry-run、uv frozen lock、wheel build、干净第二环境带 hash 安装和工作区外完整 smoke。报告包含测试数、版本、hash、命令退出码与耗时。update 脚本只在完整 gate 成功后同步状态，不会凭代码存在标记测试或实验完成。

## 未运行/未声称

正式校准、基线、消融、总体统计、论文 PR/F1/提升幅度与显著性均 NOT_RUN；所有模块 experimentally_validated=false。已有 M9 工程 trials 是实际合成执行，不是 Phase 3 SYNTHETIC_TEST 夹具，也不是正式研究数据集结果。

无真实 LLM/Provider、账户或不可逆调用；无任意原生恶意代码 OS 隔离保证；Windows 本地通过不等于远程 Linux CI 通过；临时 key 不等于生产密钥管理。Oracle 作用域是首决策/固定完整后缀/与 B6/B7 相同的有界恢复；只比较局部目标，不宣称全工作流全局最优。正式 gold 独立审阅与参数校准仍是实验启动程序的一部分。
