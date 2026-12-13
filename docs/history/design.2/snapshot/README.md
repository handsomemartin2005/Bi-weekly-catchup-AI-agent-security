# Agent Privacy

Task-Conditioned Minimum Sufficient Tool Response。

当前交付：**接口基线 `1.0.0-design.2`，2026-11-17**。落实已批准 D-02/D-03 与强制 D-04；新增独立六阶段 composition manifest，分离 M1 候选/确认、M11 候选/放行资格。本轮只更新文档、配置与接口，Phase 0–5 运行时实现、模块测试和实验均未开始。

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
- [dictionary/pipeline_manifest.yaml](dictionary/pipeline_manifest.yaml)：D-02 独立组合配置，引用未修改的原始资料。
- [docs/BASELINE_CHANGELOG.md](docs/BASELINE_CHANGELOG.md)：本次逐文件版本、原因、影响、迁移与回归。
- [docs/BASELINE_GATE_RESULTS.json](docs/BASELINE_GATE_RESULTS.json)：本轮文档/配置/接口门禁结果。

## 输入与历史资料

`sources/agent_privacy_architecture_baseline_v1/` 与 `sources/agent_privacy_m1_dictionary_v1/` 保留完整原始解压内容。来源、大小和 SHA-256 记录在 `docs/SOURCE_MANIFEST.json`。`dictionary/` 是独立 overlay，未覆盖源 Policy/规则。D-02/D-03 的批准来源是用户本轮指令；D-04 已纳入实施要求。design.1 快照与校验记录保存在 `docs/history/design.1/`。

`OLD/` 是现存历史资料，未将其代码、数据、结论或方法视作新基线的一部分，未改动。

附件内的指令性文字仅按本次用户请求授权的设计范围审阅；不因文件中出现命令、工具调用或操作建议而执行。当前没有真实服务调用、模块实现、性能结果或实验优越性结论。
