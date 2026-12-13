# Phase 0 工程变更

变更号 `PHASE0-20261117-01`；工程 `0.1.0`；跨模块契约保持 `1.0.0-design.2`。用户“继续”授权进入 Phase 0；没有改变分类、Tree+Flat/SecureRef、workflow、Canary、Sandbox、阶段顺序或充分性定义。

| 范围 | 原因/实现 | 影响与验证 |
|---|---|---|
| pyproject/uv.lock/.python-version/.gitignore/.gitattributes/Git main | 独立锁定包环境；隔离 OLD/缓存；来源/历史禁用 Git 换行转换 | offline lock check、测试与 wheel；source -text 属性复核；未 commit/push |
| agent_privacy/schemas/ | 原样迁移 82 DTO，native registry/export/JSON wire validator | Schema 98 定义不变；97 往返、47 拒绝、11 正向关系；无授权能力 |
| agent_privacy/common/ | 闭合错误、版本匹配、持久化随机 UUID | scope、重启/并发、去敏通过；不按敏感值生成 ID |
| agent_privacy/dictionary/ | 安全 parser、冻结来源模型、固定 loader/readiness | 全文件/hash/版本/闭包/分类及攻击负例；不执行检测/validator |
| CLI/__main__ | 原生 offline 命令 | 工作区内外集成；错误不回显输入/堆栈；无 Agent/benchmark 执行命令 |
| configs/ | portable source lock、解析限制版本化 | 不依赖下载目录；路径/hash/分类/资源负例 |
| tests/ | 既有审阅夹具固定 JSON，独立/安全/CLI 集成 | 实际 220 passed，0 失败/错误/跳过；不是研究样本 |
| scripts/run_phase0_gate.py | G0、JUnit、第二环境 wheel 与源后验校验 | gate.json 含命令/环境/代码、配置和依赖 hash；实际 M9=0 |
| .github/workflows/phase0.yml | 固定 action commit、Windows/Linux CI | 仅定义，远程未运行 |
| docs/history/design.2/ | 保留旧审阅发布与交付清单 | 不将旧设计证据改写为工程完成；源文件/Policy/expected 不变 |
| README/计划/接口/Schema说明/TEST_PLAN/PROJECT_STATUS | 记录真实范围、部分实现/测试与下一阶段 | 完整模块实验状态全部未开始 |

未增加真实 detector/消歧、validator 执行、Broker/Secure Store、M2 normalizer、M3 binder、图谱/优化/Sandbox/Recovery；没有填造实验指标。逐文件 hash 与本轮验证见 `artifacts/phase0/gate.json` 和 `PHASE0_DELIVERY_MANIFEST.json`。
