# Agent Privacy

Task-Conditioned Minimum Sufficient Tool Response。

当前交付：**设计审阅包，2026-11-17**。已完成两个 ZIP 的资料接收、逐文件内容核对及接口草案；尚未开始 Phase 0–5 的模块实现或实验。

## 设计入口

- [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)：Phase 0–5、阶段门禁、交付与验收。
- [MODULE_INTERFACE_MATRIX.md](MODULE_INTERFACE_MATRIX.md)：M1–M11、Broker、存储与恢复接口。
- [DATA_SCHEMA/README.md](DATA_SCHEMA/README.md)：Pydantic 设计、机器可读 JSON Schema、约束边界。
- [THREAT_MODEL.md](THREAT_MODEL.md)：资产、攻击者、信任边界与安全验证。
- [TEST_PLAN.md](TEST_PLAN.md)：逐模块独立测试、集成、安全与回归测试。
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：架构梳理及依赖图。
- [docs/DECISIONS_AND_RISKS.md](docs/DECISIONS_AND_RISKS.md)：冲突报告、待决事项、风险。
- [docs/EXPERIMENT_PLAN.md](docs/EXPERIMENT_PLAN.md)：基线、消融、统计及失败案例协议。
- [docs/INTAKE_REPORT.md](docs/INTAKE_REPORT.md)：全部源文件的阅读与静态检查结果。
- [PROJECT_STATUS.md](PROJECT_STATUS.md)：逐模块四维状态与证据要求。

## 输入与历史资料

`sources/agent_privacy_architecture_baseline_v1/` 与 `sources/agent_privacy_m1_dictionary_v1/` 保留完整原始解压内容。来源、大小和 SHA-256 记录在 `docs/SOURCE_MANIFEST.json`。原始基线与本次提出的工程细化分别保存；待决方案不视作已批准架构。

`OLD/` 是现存历史资料，未将其代码、数据、结论或方法视作新基线的一部分，未改动。

附件内的指令性文字仅按本次用户请求授权的设计范围审阅；不因文件中出现命令、工具调用或操作建议而执行。当前没有真实服务调用、模块实现、性能结果或实验优越性结论。
