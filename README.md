# Agent Privacy

Task-Conditioned Minimum Sufficient Tool Response。

工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 379 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。

M1–M11、Broker、三层 Enhanced Canary、全状态 Sandbox/Checkpoint Replay 和有界恢复已接入四域受保护 Mock 工作流。C1–C9/101 子类、Tree + Flat Registry + Secure Reference、Schema Required ≠ Task Necessary，以及 D-02/D-03/D-04 保持不变。当前停止在正式实验前，不把代码、工程测试或实际 M9 合成反事实运行当成研究实验结论。

## 运行与门禁

```powershell
uv --cache-dir .uv-cache sync --frozen --all-groups
uv --cache-dir .uv-cache run --frozen python -m agent_privacy validate-sources
uv --cache-dir .uv-cache run --frozen python -m agent_privacy check-schemas
uv --cache-dir .uv-cache run --frozen python -m agent_privacy workflow-smoke --domain commerce
uv --cache-dir .uv-cache run --frozen python scripts/run_workflow_gate.py
uv --cache-dir .uv-cache run --frozen python -m agent_privacy study validate --dataset artifacts/preparation/tasks.jsonl
uv --cache-dir .uv-cache run --frozen python -m agent_privacy study run --dataset artifacts/preparation/tasks.jsonl
```

`study run` 默认仅生成/检查计划，不创建正式结果、不执行 Agent。未来正式执行还需显式 `--execute`、冻结协议和私密 32-byte Canary key；本轮没有使用。默认准备集 96 个合成任务、60 个模板族，按 development/calibration/test 隔离；确认性计划仅 test 的 48 例、校准计划仅 calibration 的 24 例，包含单步查询、多步事务及失败场景。B0–B7、15 个消融/来源/匹配变体和有限候选空间 Oracle 已有运行入口。结果与统计值仍为 NOT_RUN/null。

`validate-sources` 是 source-only 静态命令，其 `--require-implemented-validators` 仍拒绝缺实现的源登记；实际 detector 使用独立运行时 registry。10 个确定性 validator 已实现，ICD 无版本代码表时仍 UNAVAILABLE。原 6 例 expected 未变，已由真实 detector 回归执行。

## 交付入口

- [工作流交付报告](docs/WORKFLOW_DELIVERY.md)、[完整门禁](artifacts/workflow/gate.json)、[JUnit](artifacts/workflow/all-tests.xml)。
- [实施计划](IMPLEMENTATION_PLAN.md)、[逐模块状态](PROJECT_STATUS.md)、[接口矩阵](MODULE_INTERFACE_MATRIX.md)、[架构](docs/ARCHITECTURE.md)。
- [Schema](DATA_SCHEMA/README.md)、[Threat Model](THREAT_MODEL.md)、[测试计划](TEST_PLAN.md)。
- [实验准备](docs/EXPERIMENT_READINESS.md)、[原实验设计](docs/EXPERIMENT_PLAN.md)、[变更清单](docs/WORKFLOW_CHANGELOG.md)。
- [裁决/风险](docs/DECISIONS_AND_RISKS.md)、[完整来源审阅](docs/INTAKE_REPORT.md)、[323 个来源哈希](docs/SOURCE_MANIFEST.json)。

## 能力边界

当前是 4 域、12 个注册 Mock Tool、封闭 Mock Agent 与新进程分支。bootstrap 后拒绝文件读写/stat、网络、子进程和 ctypes；不是任意恶意原生代码的 OS 级沙箱。没有真实 provider、支付、邮件或预订 adapter。Store 使用 AES-GCM/ACL/TTL；生产密钥配置、服务重启身份管理与 OS 防护仍属部署责任。Windows 本地已验证；远程 Windows/Linux CI 仅有定义、未执行。

`sources/` 保留两个 ZIP 的完整 323 文件；原 Policy/分类/规则/expected 未改。`dictionary/pipeline_manifest.yaml` 是独立 overlay。`OLD/` 未改。附件中的命令性文字是资料，不能覆盖用户要求。历史 design.1/design.2/Phase 0 记录只描述当时阶段，不作为当前状态。本公开仓库发布源码、配置、文档、测试和可复核的摘要产物；数据集、原始批量运行结果、原始 trace、缓存和本地材料不纳入版本库。

