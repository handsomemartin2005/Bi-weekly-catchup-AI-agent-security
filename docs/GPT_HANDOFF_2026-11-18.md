# Agent Privacy 项目交接报告

日期：2026-11-18。面向 GPT 网页端审阅。报告依据本地代码、工程门禁和实际运行记录编写；本轮重新核对了两次试跑的记录数量、结果以及代码和配置哈希，没有重新执行全量测试。

**当前结论：项目已有可运行的封闭 Mock 原型，Phase 0–4 的工程门禁已通过，Phase 5 已开始小规模校准试跑。完整研究实验和真实 LLM 实验尚未完成。** “已实现”“测试通过”“接入批量实验”“研究效果得到验证”必须分别判断。此前笼统称“全部弄好了”不够准确。

**1. 项目要解决的问题**

在工具响应进入 Agent 上下文前，根据任务当前步骤和后续工作流，选择足以完成任务、同时减少敏感信息暴露的响应表示。保留、脱敏、布尔化、区间化、聚合、句柄替代、删除等表示可组合使用；不确定的组合通过 Sandbox 反事实运行检验，必要时走有预算的补充披露。

系统保护的是 Tool → Agent 的数据边界。完整响应先进入可信 Broker，Agent 获得经独立核验后重建的响应。研究同时评价任务最终状态、敏感字段暴露、恢复成本和运行开销。

**2. 已接收的基线和不能改变的要求**

两份 ZIP 已完整解压和审阅：M1 Dictionary 320 个文件，Architecture Baseline 3 个文件，共 323 个文件，有逐文件哈希记录。附件中的命令性文字作为资料审阅；用户请求和正式裁决决定实施范围。原始源文件、M1 Policy、C1–C9 和 101 个二级类别保留。

- M2 保留 Tree + Flat Registry + Secure Reference。
- Schema Required 与 Task Necessary 严格分开。
- M6 分析后续工作流依赖。
- M7 保留直接传播、变形传播和多值配对行为依赖三层设计。
- M9 包含 Sandbox 与完整状态 Checkpoint Replay。
- 所有实验使用合成数据和 Mock Tool，禁止真实支付、邮件发送等不可逆操作。
- 每模块分别记录设计、实现、测试、实验状态；架构冲突先报告。

用户已批准三个关键裁决：

| 裁决 | 已确定的要求 |
| --- | --- |
| D-02 | 保留原始 DETECTION_POLICY；增加独立 pipeline_manifest，顺序为 REGEX → DICTIONARY → CONTEXT → VALIDATION → CROSS_CATEGORY_LINKAGE → MULTI_LABEL_MERGE。登记 8 个跨类规则文件及 validator 版本/哈希。缺 validator 返回 UNKNOWN/CANDIDATE；共现不足以确认同一主体。 |
| D-03 | 保持 Phase 0–5。Phase 3 实现 M11 接口和求解逻辑，缺实际充分性证据返回 EVIDENCE_UNAVAILABLE；SYNTHETIC_TEST 不能授权放行。Phase 4 接实际 M9 证据。 |
| D-04 | 候选、格式验证与最终子类确认分离；宽泛词表只能产生候选，确认状态允许 CONFIRMED、REJECTED、UNKNOWN。 |

**3. 当前实现及证据范围**

工程版本 0.2.0，核心接口 1.0.0-design.2，Python 3.11.9。Pydantic/JSON Schema、架构、接口矩阵、Threat Model、测试计划和实施计划均已建立。已有 12 个注册 Mock Tool，覆盖 Commerce、Calendar、Messaging 和 Travel。

| 模块 | 当前实现 | 证据范围或尚缺内容 |
| --- | --- | --- |
| M1 敏感检测 | 六阶段流水线、候选/确认分离、validator 注册 | 本地测试；未完成自然语料上 101 子类的 PR/F1 评估。缺 ICD 代码表保持 UNKNOWN/UNAVAILABLE。 |
| M2 规范化 | Tree、Flat Registry、Secure Reference，JSON/XML/TEXT 处理 | 模块测试；当前端到端工作流使用 JSON。 |
| M3 工具契约 | declared/inferred 契约、结构/语义约束和字段绑定 | 本地测试与 Mock 工作流；未接真实 provider。 |
| M4 离线图谱 | 从 M1 和工具契约元数据建图，provenance、版本、哈希、发布和回滚 | 当前快照 514 个节点、2,381 条边；未证明真实工具领域覆盖及关系质量。 |
| M5 在线匹配 | 工具/路径/规范名/别名匹配、词项相似度匹配、局部子图和 UNKNOWN | 已接运行时。当前 SEMANTIC 方法是词项集合相似度，不是已接入的 LLM 或 embedding 匹配器。 |
| M6 必要性 | Field → Fact → Parameter → Condition，考虑后续步骤 | 已接 Mock 工作流；当前任务提供结构化工作流信息，真实 Agent 计划变化尚未评估。 |
| M7 Enhanced Canary | 格式化注入、直接/变形观测、独立多值配对行为检测 | 直接/变形观测已接七类位置；行为依赖仅有独立测试，批量 runner 仍输出 NOT_TESTED。 |
| M8 表示库 | 10 种表示及组约束、用途绑定句柄 | 本地测试和试跑；未完成逐表示充分性与泄露评估。 |
| M9 Sandbox/Replay | 隔离子进程、完整状态 checkpoint、反事实后缀、独立确认和最终状态 oracle | 已实际运行；隔离范围是封闭 Mock/Python 进程，未验证任意恶意原生代码或真实服务。 |
| M10 成本 | 敏感度、精度、可链接性、传播和恢复成本 | 工程默认权重，calibrated=false；成本是排序指标，不能解释为实际隐私损害概率。 |
| M11 优化 | greedy/beam/有界枚举、约束过滤、ResponsePlan、充分性门禁 | 已接 M9 实际证据和 Enforcer；未完成效果与最优性实验。 |
| Broker/Store/Enforcer | 隔离原文、权限、独立重建和核验、交付凭证 | 本地安全/集成测试；不等于生产部署认证。 |
| Recovery/Ledger | 补充请求、累计预算、原子提交、幂等恢复 | 本地测试；首批四域试跑未触发恢复，不能据此声称恢复有效。 |

已有全量工程门禁记录：379 项通过，0 失败、0 错误、0 跳过。上一轮针对 M4/M5/M7/M9 的 17 项测试也全部通过。模块独立/集成测试不能替代研究实验。

**4. 实验数据与执行机制**

已生成 96 个合成任务、60 个模板族，分为 development 24、calibration 24、test 48。同模板族不跨 split。包含单步查询、多步事务、guard、重复查询和若干失败场景。

Gold 标注由生成器产生，尚未完成独立人工审阅。敏感标签、必要性和最终状态判据与合成任务设计有关，不能当成独立自然语料真值。

已实现 B0–B7 入口：完整响应、静态白名单、Schema Required 启发式、Regex/Dictionary 遮蔽、敏感度优先、任务必要性优先、贪心求解、完整系统。另有 15 个消融/契约/匹配变体和有限候选空间 Oracle 入口。完整矩阵未运行。

CalibrationProtocol 用于校准集，FrozenProtocol 用于锁定测试集，执行绑定数据、代码和配置哈希。默认 dry-run；实际执行需显式 --execute 和本地私密 Canary key。两次试跑均已实际执行。密钥不随报告提供。

当前 Oracle 仅比较首个决策、固定后缀、相同有界恢复下的局部目标。有限空间全枚举属于经验评估，截断标为 EMPIRICAL_APPROXIMATE，不代表全工作流最优。

**5. 已实际跑出的结果**

第一次运行：phase5-pilot-20261118。从 calibration 的 guarded_transaction 家族中按 case ID 排序，每域选第一例；每例运行 B0 和 B7，seed=0，共 8 条记录。全部完成，基础设施错误 0。相同任务、干预后的实际环境输入和配对 checkpoint 哈希已核对。

| 领域 | B0 最终状态 | B7 最终状态 | B0 暴露敏感字段 | B7 暴露敏感字段 |
| --- | --- | --- | ---: | ---: |
| Calendar | 正确 | 正确 | 7 | 1 |
| Commerce | 正确 | 正确 | 10 | 1 |
| Messaging | 正确 | 正确 | 7 | 1 |
| Travel | 正确 | 正确 | 8 | 2 |
| 合计 | 4/4 | 4/4 | 32 | 5 |

这里的字段数按每个 episode 的观测字段去重后累计。B0 的 32 个暴露字段均为原始精度；B7 的 5 个中仅 1 个为原始精度。该结果仅描述这四个任务。

B7 实际执行 640 次 M9 反事实试验，由 32 个隔离进程执行；最终选用 12 条实际 M9 证据。640 是内部试验次数，不能当成 640 个独立任务样本。工程参数为每组 20 次、单侧 α=0.05、充分性门槛 0.8；搜索和确认 seeds 分开。

本轮 M5 共观察到 67 次工具路径精确匹配。B7 禁止位置的已识别直接/变形 Canary 事件为 0，只能说明受测注入字段和检测方式下的观测结果；行为依赖为 NOT_TESTED。

第二次运行：phase5-diagnostics-20261118。复用上述 Commerce 任务，运行 B7 和 6 个组件变体，共 7 条记录，基础设施错误 0。

| 变体 | 结果与观察 |
| --- | --- |
| B7 | 最终状态正确，20 次工具路径精确匹配。 |
| 去 M4 | 正确；空图谱，20 个字段全部未匹配。 |
| 去 M5 | 正确；图谱保留，20 个字段全部未匹配。 |
| 去 M7 辅助输入 | 正确；部分成本分数改变，最终暴露字段数未变。 |
| 去 M9 | 返回 EVIDENCE_UNAVAILABLE，任务未完成，暴露字段 0。 |
| 冷启动替代 Replay | 正确；M9 试验数与 B7 相同；单次计时不足以证明加速。 |
| 近似匹配 | 正确；5 次规范名精确匹配、15 次词项相似度匹配。 |

合计 15 条 episode 记录不等于 15 个独立任务：组件诊断复用了第一批的 Commerce 任务。第一批和第二批均为试跑/探索性诊断，不能合并包装成确认性结果。

**6. 必须补齐或厘清的内容**

1. **Canary 行为依赖批量测量。** 算法及正负例测试存在，尚未接入正式 runner；还需要多值配对、负对照/sham、测量干扰、结果记录和统计。当前“去 M7”仅移除辅助输入，不能代替三层 Canary 完整评估。
2. **M4/M5 消融可辨识性。** 当前两个开关都向下游给出空匹配，无法分别估计贡献；不能把结果相同解释为图谱无用，也不能擅自更换研究方法。应先明确各自要检验的因素及允许的替代机制，再更新接口/实验设计和回归。
3. **真实 LLM 尚未接入。** 目前是固定 Mock Agent 和显式任务 DSL。后续需要模型适配、模型与采样配置、API/本地推理预算、上下文与工具调用/恢复边界以及可重放状态定义。真实模型实验仍使用合成数据和 Mock Tool。
4. **校准与证据。** 仍需独立复核 gold、完成校准、冻结阈值/权重/预算/主指标，再跑 test。未生成完整 B0–B7、Oracle、15 变体、多 seeds 的确认性结果或逐模块实验包。
5. **统计和消融解释。** 四个任务全成功时 bootstrap 产生的 [1,1] 是退化区间，不能据此断言总体成功率 100%。去 M9 导致拒绝是门禁的预期行为，不是 M9 判别精度或因果收益的证据。有限 Mock 随机重复也不能推出真实 LLM 的成功率保证。
6. **状态文档同步。** PROJECT_STATUS、EXPERIMENT_READINESS、PHASE5_PILOT 已记录试跑；README、COMPLETION_AUDIT、部分决策文档及状态生成脚本仍有实验前停止点的描述。应按版本/时间解释历史证据，后续统一维护当前状态，避免脚本再次覆盖为“全部 NOT_RUN”。

上述第 1、2 项是最近试跑明确暴露的两处缺口，不代表其余科研和模型接入工作都已完成。

**7. 建议 GPT 网页端审阅的事项**

请基于以上已完成内容审查下一阶段，不重开整体 M1–M11 架构，也不要将现有工程测试数解释为方法有效。重点给出：

- M7 行为依赖怎样接进批量实验，才能测到依赖并控制注入干扰？
- 如何在不改变原方法的前提下区分 M4 和 M5 的实验作用？若无法分开，应如何诚实限定结论？
- 接入真实 LLM、继续使用 Mock Tool 时，Sandbox/Replay、Broker 和充分性证据还需要哪些接口与验收？
- 进入锁定测试集前，哪些数据审阅、校准、统计和模块实验是必需门槛？

以上是请求审阅的建议问题，不是已经批准的架构变更。

**8. 本地工件与复现定位**

工作区：D:/PyCharmPojects/AI_Agent_Privacy_Research_Workspace。Git 为 main，目前无 commit，所有工程变更仍在本地，未推送。

- 原始来源：sources/；审阅和完整性记录：docs/INTAKE_REPORT.md、docs/SOURCE_MANIFEST.json、configs/source_lock.json。
- 设计：IMPLEMENTATION_PLAN.md、MODULE_INTERFACE_MATRIX.md、docs/ARCHITECTURE.md、DATA_SCHEMA/、THREAT_MODEL.md、TEST_PLAN.md。
- 工程证据：artifacts/workflow/gate.json、artifacts/workflow/all-tests.xml。
- 数据清单：artifacts/preparation/tasks.manifest.json。
- 最新试跑说明：docs/PHASE5_PILOT.md。
- 四域试跑：benchmarks/results/phase5-pilot-20261118/。
- 组件诊断：benchmarks/results/phase5-diagnostics-20261118/。
- 两个结果目录均有 run_manifest.json、episodes.jsonl、module_metrics.jsonl、comparison.csv、ablation.csv、analysis.json、failures.jsonl、report.md。文件存在不表示全部方法或消融已经运行；范围以 manifest 中的 methods 和实际记录为准。

本轮核对：两次运行均 COMPLETED、基础设施错误均为 0，当前代码与配置哈希和两次运行一致。

- 代码哈希：7d4bc0c77659829733071ecd64ef8efc4518cda988982393bc6d60f2d86122fd
- 配置哈希：79d8a0cf931a97e6e5bcc00fb97c1678ffea8ea7fd978c2a4b70ab977595dfb9

本报告不含 API 凭据、私密 Canary key 或原始私有 trace。网页端无法直接打开本地路径；这些路径用于后续向 Codex 核查工件。
