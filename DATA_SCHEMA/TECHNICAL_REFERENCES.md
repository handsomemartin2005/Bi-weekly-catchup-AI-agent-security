# 技术依据与核验边界

核验日期：2026-11-17。仅查询官方公开技术资料，未将用户项目内容发送给外部站点。

- Pydantic 官方 JSON Schema 文档：`https://docs.pydantic.dev/latest/concepts/json_schema/`；访问重定向与内容 SHA-256 见 `../docs/TECHNICAL_SOURCE_CHECK.json`。用于核对 `model_json_schema(mode="validation")`、Draft 2020-12 与序列化/校验模式区别。
- Pydantic 官方 ConfigDict API：`https://docs.pydantic.dev/latest/api/config/`；实际解析地址见核验 JSON。用于核对 strict、extra、validate_default、hide_input_in_errors、allow_inf_nan 等配置。
- 统计公式候选参考：NIST/SEMATECH e-Handbook，`https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm`。本次 HTTPS 读取失败，**未完成在线内容核验，不将其作为已核实引文**。实验计划中的 Wilson 公式是明确提交的计算定义，Phase 4 仍需用独立实现核对，并在正式实验前锁定统计方法。

当前全局环境读取为 Python 3.11.9、Pydantic 2.14.1、jsonschema 4.26.0、PyYAML 6.0.3、pytest 8.4.2；这是本机观测而非跨平台兼容承诺或工程依赖锁。

日志处理特别注意：`hide_input_in_errors` 不等于所有异常 API 都自动去敏。实现只能输出项目自定义 ModuleFailure，必须主动剥离 input/context/异常文本；不得直接序列化 ValidationError 或它的 errors() 结果。
