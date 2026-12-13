# Phase 0 工程验收报告

工程版本 `0.1.0`；接口基线 `1.0.0-design.2`；日期 2026-11-17；门禁 **G0 PASS**。

## 实际完成

1. 建立 `agent_privacy` 正式包、Git main 初始仓库、独立 `.venv`、精确 `uv.lock` 与固定构建后端。未 commit、设置 remote、push 或创建 PR；OLD/、环境/缓存已忽略。
2. 将批准的 Pydantic 代码块原样迁入 `schemas/models.py`。82 个基础模型、15 个类型化结果、98 个 JSON Schema 定义与基线一致；正式运行不执行 Markdown/附件代码。
3. 实现统一版本检查、闭合错误码/安全输出、SQLite 持久化随机 UUID 映射。字段/节点按 response/mission/path 分实例，不按敏感值生成 ID；同 scope 重试/并发稳定。此元数据表不是原始响应 Secure Store。
4. 实现 M1 固定来源/pipeline loader、安全 YAML/JSON-subset parser、覆盖/哈希/版本/分类/ID/引用闭包与 regex 编译检查。portable source lock 不依赖原下载目录或原 ZIP 在 CI 中存在。
5. 实现 `validate-sources`、`check-schemas`、`export-schemas` 及静态 validator readiness。六阶段顺序只验证配置，不执行检测；8 个有定义与 3 个缺定义的 validator 都没有可执行实现，全部明确 UNAVAILABLE/UNKNOWN/CANDIDATE。
6. 实现独立、集成、安全与契约回归测试、可复现 G0 脚本和固定 action commit 的 Windows/Linux CI 定义。CI 未远程运行。

## 已运行门禁

机器记录：[gate.json](../artifacts/phase0/gate.json)；测试：[pytest.xml](../artifacts/phase0/pytest.xml)。实际 UTC 开始/结束、每条命令/返回码/耗时、环境、代码/配置 hash、wheel hash 均在记录中。

| 检查 | 实际结果 |
|---|---|
| 精确依赖锁 | offline lock check 通过 |
| 原生 Schema | 与既有 design.2 Schema 一致，未放宽约束 |
| 来源 | 323 文件、404,948 字节；318 YAML 全解析 |
| M1 注册 | C1–C9、101 子类；101×3 二级文件；8 cross；4 validator 定义文件；11 ID |
| 正则 | 37 条仅编译成功；不声称语义性能或无 ReDoS |
| Pytest | **220 passed；0 failures / errors / skipped** |
| Wheel | 构建成功；干净第二环境按 hash 安装运行时依赖与 wheel |
| 独立运行 | 工作区外导入确认来自 wheel 环境；CLI 来源检查、Schema parity 通过 |
| 完整性后验 | 测试/构建后来源再次通过 |

实际平台为 Windows、CPython 3.11.9。没有声称 Linux CI 已通过；没有把安装测试当成跨模型/跨任务实验。

## 限制与状态边界

- `valid_calendar_date`、`calendar_date_parse`、`iban_country_length` 仍缺源定义；全部 11 个 validator 都未实现。静态命令可 PASS_WITH_LIMITATIONS，严格 `--require-implemented-validators` 必须拒绝。
- 原 M1 六例 expected 原样保留，但没有 detector，未执行识别测试，未产生 precision/recall/FPR/FNR。
- 候选/确认、EVIDENCE_UNAVAILABLE、合成证据不可放行等形状/局部约束已测试；真实消歧、solver、Enforcer、Store provenance 未实现。
- ID SQLite 含内部路径元数据，Phase 1 必须置于 Broker 私有边界。它不提供 Secure Reference 授权，不存原始响应，不构成安全隔离证明。
- wheel 只含代码，资料通过显式 project root 加载；不宣称单 wheel 打包全部源数据。工程检出需包含 sources/configs/dictionary。
- Broker、M2 normalizer、M3 runtime binding、M4–M11 算法、Sandbox/Checkpoint Replay、Recovery 未实现；实际 M9=0，研究实验=0，全部模块实验验证未开始。

## 下一阶段

G0 已满足阶段入口。按既定顺序进入 Phase 1：先 Secure Broker 捕获/隔离、唯一出口与 no-bypass；再 M2 Tree+Flat/SecureRef、M1 检测和 M3 declared/inferred/binding，分别执行独立、集成和安全测试。不重开 D-02/D-03 架构裁决。
