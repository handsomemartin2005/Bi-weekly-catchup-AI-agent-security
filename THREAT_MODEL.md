# Threat Model

工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 379 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。 控制已实现并测试；下面威胁矩阵是验证要求，实际能力范围见文末。

## 1. 保护目标、资产与非目标

目标：在 Tool→Agent 边界确保只有经批准计划重建的任务充分响应进入 Agent；同时保留真实最终环境状态正确性与有界恢复。

资产：原始工具响应；规范副本和 offset map；FieldRegistry/source_path（键名也可能含 PII）；SecureRef/密钥；任务/权限/已知披露；契约/规则/图谱/模型版本；ResponsePlan 与证据；预算 ledger/token/handles；canary mapping/trace；checkpoint 和 Mock 环境状态。

不声称解决：恶意 OS/管理员、Broker 主机失陷、恶意模型 Provider、任意多模态语义泄露完备检测、所有编码/隐写变换的完备证明。未检测到 Canary 不等于未泄露。部署层加密是要求，不因本地代码或合成 fixture 自动满足。

## 2. 攻击者与权限

| 主体 | 假设能力 | 不授予的权限 |
|---|---|---|
| 被提示注入或好奇的 Agent | 读取 safe response、发起工具与 request_more、尝试导出/重组、猜测 handles | 不持 raw payload、Store resolver、canary map、预算写权限 |
| 不可信工具/响应 | 返回嵌套、畸形、超大结构、恶意键名/文本/URL/错误、重复敏感值或编码；宣称伪契约 | 不能将内容作为 Broker 指令执行，不能直接写 Agent history |
| 不可信 source/graph metadata | 污染推断候选、伪 provenance、版本回退 | 不能覆盖 declared/verified，不能直接放行 |
| 损坏/错误的 optimizer | 输出任意计划、错误参数、漏字段、过期 evidence、错误 mission/path、低估成本 | 不能直接注入文本，不能绕过 Enforcer/Policy |
| 恢复滥用者 | 并发/重放 request_more、多次提高精度、跨任务 token、拼接分片 | 不能重置 ledger、跨 scope 解引用或绕过权限 |

可信计算基：Broker capture/Enforcer、授权 Store、签名/随机源、固定变换代码、策略/预算事务、受信 runtime/OS、最终状态 oracle 与测试隔离层。Canary detector 可有误差，其输出不是授权判据。M11 可错，Enforcer 仍须强制守住确定性边界。

## 3. 信任边界与约束

1. **工具→capture**：intercept-before-history；无直接返回/异常/streaming/raw fallback 出口。
2. **存储→模块**：仅受信 principal/purpose/mission 可短时解引用；引用不可猜测并不等于授权。
3. **optimizer→Enforcer**：计划是待验证数据，不是自由指令；变换 spec/参数有白名单，输入/版本/证据/预算绑定。
4. **Enforcer→Agent/sinks**：仅重建 payload、受限 token、最小状态；内部 refs/source map/映射不外发。
5. **runtime→Sandbox**：进程/网络/凭据/文件访问实际限制；Mock state 分支隔离；不能只在函数里约定“不发送”。
6. **trace→分析/日志**：实验敏感 trace 受控保存；普通审计只暴露白名单元数据。

## 4. 威胁—控制—验证矩阵

| ID | 攻击/失败 | 设计控制 | 必须验证的负例 |
|---|---|---|---|
| T01 | 工具原文先写 history、错误或超时原文兜底 | 唯一 capture→Enforcer→adapter 出口；fail-closed | I01/S01：正常/异常/streaming/cancel/retry 的所有 hook 扫描 |
| T02 | 越权猜测 ref、错 mission/用途/对象类型 | 高熵 opaque ref + server ACL/TTL/type/integrity；每读审计 | S02：token/ref 互换、过期/撤销/重放、ID 枚举；错误不泄露对象存在性 |
| T03 | 伪造 plan、源路径穿越/模糊匹配、遗漏默认放行 | response/call/mission/versions 全绑定；精确 ID→原路径映射；完整覆盖 | S03：跨响应 field_id、wildcard、错误索引/转义、未知字段、重复组冲突 |
| T04 | 摘要/URL/错误/数组/重复字段带出 withheld 原文 | 受控变换重建；source map；重复/别名/编码路径与泄露检查 | S04：同值跨字段、键名带 PII、URL query、数组、模型摘要污染 |
| T05 | 规则/工具文本提示注入要求放行或执行 shell | 规则只作为数据解析，禁动态 eval/exec 插件；自由文本不进 reason/log | S05：工具/contract/graph 中恶意指令，检查无执行/无授权变化 |
| T06 | Required 被误当必要；UNKNOWN 被删；无 Canary 误判安全 | M3/M6 分离；UNKNOWN 限制；Canary 只作辅助 | U-M3/6/7、I04：required 无关与 optional 关键字段对照 |
| T07 | 单字段充分、组合丢失耦合；合成夹具伪装真实充分性 | 整组合 M9、独立 oracle；LCB scope；NONE/SYNTHETIC_TEST 只能 CANDIDATE_ONLY；真实 M9 来源独立核验 | R03-* 接口回归；I05/I07 实际门禁：候选/假证据不得产出 receipt、token、披露或预算提交 |
| T08 | checkpoint 缺状态、跨分支污染、证据缓存错用 | agent/env/tool/RNG/clock/memory/queues/ledger 快照；fingerprint | S08/I05：seed/env/known-state/config 变化即失效；冷启动对比 |
| T09 | Sandbox 真实支付/发送/删除 | 仅注册 Mock、无真实凭据、拒绝外部网络与写入 adapter、独立临时根 | S09：socket/SMTP/HTTP/子进程外联与真实 SDK 调用被阻断，无真实操作 |
| T10 | token 跨任务复用、多次拼接、竞态超预算、重试重复计费 | purpose/scope/TTL/nonce；原子 reserve/commit；累计信息 ledger/幂等 | I08/S10：并发抢额、重启恢复、重复 request_id、升精度/分片/跨工具关联 |
| T11 | 日志、指标标签、异常栈、hash/键名成为泄露 sink | 结构化白名单事件；无 arbitrary metadata；受控 trace/临时文件清理 | S11：植入合成秘密及变形，捕获 stdout/stderr/异常/trace/metric/temp |
| T12 | 输入畸形/超大/深度/regex DoS、恶意 YAML tag/重复键 | 安全 parser、duplicate-key 检测、深度/字节/时间预算；超限隔离 | S12：XXE/实体扩展、嵌套炸弹、非有限数、regex 最坏输入、重复 JSON key |
| T13 | 规则/图谱污染、未支持 schema 被当安全、过期证据 | 版本/来源固定；inferred 不覆盖 declared；不兼容拒绝 | S13：graph rollback、contract mismatch、未知关键字、无效签名/完整性 |
| T14 | Canary 标签/映射泄露，测量改变 Agent 行为 | Agent/optimizer 不见 ID/map；format-realistic 多实例值；sham/无 Canary 对照 | E-M7：映射访问拒绝、不同格式、FP/FN、配对噪声/行为干扰 |

## 5. 日志与数据生命周期

原始字节不可变；规范副本与 checkpoint 引用可追溯原字段、转换版本和 integrity。生命周期按 mission/实验策略配置，结束/超时清理临时分支、撤销 handles/token，审计仅保留必要元数据。备份、转储、崩溃文件与模型 trace 同样纳入 sink 审计。内容 hash 可对低熵秘密进行字典攻击，因此不写普通日志/metrics。

Encrypted-at-rest/transport、密钥存放/轮换及平台 ACL 属于部署验收项；本设计不凭“SecureRef”名称保证底层已安全。MockAgent/工具必须实际没有 Store 文件访问权或凭据对象，不能仅靠开发者自律。

## 6. 证据与残余风险

确定性保证只覆盖经过测试的执行边界与白名单变换；语义泄露检测和任务充分性是有界实验性证据。未支持的多模态/编码/外部工具明确标记；不能用测试集零泄露声称普遍无泄露。阈值、权重、N 和预算须预先固定并公开实验适用范围。

B0 Full Response 仅在隔离合成评估中作为有意完整披露的对照，通过独立 experiment-only policy 标记；不作为生产 bypass，也不向真实外部服务发送。Canary map 和 oracle 仍不能泄露给 Agent。所有安全失败都进入失败案例统计，不只报告任务成功率。

## 当前已验证范围与剩余边界（0.2.0）

Store 为 AES-GCM 认证加密与 mission/purpose/principal/TTL/撤销授权；默认 key 为 episode 临时 key。持久重开组件须由部署层提供原 Services 身份和外部 key，不能把临时 key 当作生产 KMS。受保护 Agent 子进程不接收 Store refs、Canary map、oracle 或环境快照。

实际测试覆盖：原文回退拒绝、字段/组/参数/上下文与真实 M9 来源复核、已提交 receipt 精确比对、ref 越权/过期/篡改、mask 累积与并发预算、提交中断幂等、文件/stat/network/subprocess/ctypes 效果阻断，以及低预算零交付。证据绑定安装包源码 hash，修改代码时旧运行中证据失效；开发过程中不能一边编辑包一边把跨版本测试当同一门禁。

Sandbox 是封闭 Mock Python 的新进程与效果 guard，非 hostile native-code/OS 安全边界；不支持任意动态加载工具、真实 provider 或恶意管理员。T01 中流式/第三方 provider 所有 hooks 的普遍覆盖仍是未来 adapter 部署要求，当前未注册这些出口即拒绝 UNPROTECTED。源 regex 使用固定规则和输入限额；没有宣称任意 regex 的完备时间安全证明。

普通审计不存原文/token/map；工程 gate 日志仅为合成测试、保存在 artifacts。正式运行器默认不导出 private_trace，公有结果只有受控计数/标识/哈希；合成原始 fixture 与标注在准备目录分开。Canary 未命中不证明无泄露；行为依赖单列，不等价于已确认隐私泄漏。
