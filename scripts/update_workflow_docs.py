"""Synchronize the current delivery record from a successful engineering gate."""
from __future__ import annotations
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def write(path,text):
    target=ROOT/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(text.strip()+'\n',encoding='utf-8')


def intro(path,text):
    target=ROOT/path;parts=target.read_text(encoding='utf-8').split('\n\n')
    if len(parts)<2:raise ValueError('DOCUMENT_STRUCTURE_CHANGED')
    parts[1]=text;target.write_text('\n\n'.join(parts),encoding='utf-8')


def replace_paragraph(path,prefix,text):
    target=ROOT/path;parts=target.read_text(encoding='utf-8').split('\n\n');found=[i for i,p in enumerate(parts) if p.startswith(prefix)]
    if not found:
        aliases={'接口版本：':'工程 `0.2.0`','用户“继续”已授权':'持久目标为','`agent_privacy/` 已建立':'`agent_privacy/` 是正式包',
            '本轮环境为独立':'当前本地为独立','本轮没有变更分类':'分类、方法','已实现且已运行：':'当前已运行命令：',
            '真实工程记录为':'历史 G0 记录：'}
        alternate=aliases.get(prefix)
        if alternate:found=[i for i,p in enumerate(parts) if p.startswith(alternate)]
    if len(found)!=1:raise ValueError('DOCUMENT_TARGET_CHANGED:'+path)
    parts[found[0]]=text;target.write_text('\n\n'.join(parts),encoding='utf-8')


def append_once(path,heading,text):
    target=ROOT/path;body=target.read_text(encoding='utf-8')
    if heading in body:body=body[:body.index(heading)].rstrip()+'\n'
    target.write_text(body.rstrip()+'\n\n'+heading+'\n\n'+text.strip()+'\n',encoding='utf-8')


def main():
    gate=json.loads((ROOT/'artifacts/workflow/gate.json').read_text(encoding='utf-8'))
    if gate['status']!='PASS_ENGINEERING_EXPERIMENT_READY':raise SystemExit('SUCCESSFUL_FULL_GATE_REQUIRED')
    from agent_privacy.experiments.runner import version_manifest
    if version_manifest(ROOT)!=gate['versions']:raise SystemExit('STALE_GATE_FOR_CURRENT_IMPLEMENTATION')
    n=gate['tests']['tests'];versions=gate['versions'];prep=gate['preparation']
    common=f'工程 `0.2.0`；接口 `1.0.0-design.2`；更新 2026-11-18；状态 `PASS_ENGINEERING_EXPERIMENT_READY`。本地 {n} 项测试通过，0 失败/错误/跳过；最终证据见 `artifacts/workflow/gate.json`。正式实验均为 NOT_RUN。'
    write('README.md',f'''# Agent Privacy

Task-Conditioned Minimum Sufficient Tool Response。

{common}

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

`study run` 默认仅生成/检查计划，不创建正式结果、不执行 Agent。未来正式执行还需显式 `--execute`、冻结协议和私密 32-byte Canary key；本轮没有使用。默认准备集 {prep['cases']} 个合成任务、{prep['families']} 个模板族，按 development/calibration/test 隔离；确认性计划仅 test 的 {prep['planned_test_cases']} 例、校准计划仅 calibration 的 {prep['calibration_cases']} 例，包含单步查询、多步事务及失败场景。B0–B7、15 个消融/来源/匹配变体和有限候选空间 Oracle 已有运行入口。结果与统计值仍为 NOT_RUN/null。

`validate-sources` 是 source-only 静态命令，其 `--require-implemented-validators` 仍拒绝缺实现的源登记；实际 detector 使用独立运行时 registry。10 个确定性 validator 已实现，ICD 无版本代码表时仍 UNAVAILABLE。原 6 例 expected 未变，已由真实 detector 回归执行。

## 交付入口

- [工作流交付报告](docs/WORKFLOW_DELIVERY.md)、[完整门禁](artifacts/workflow/gate.json)、[JUnit](artifacts/workflow/all-tests.xml)。
- [实施计划](IMPLEMENTATION_PLAN.md)、[逐模块状态](PROJECT_STATUS.md)、[接口矩阵](MODULE_INTERFACE_MATRIX.md)、[架构](docs/ARCHITECTURE.md)。
- [Schema](DATA_SCHEMA/README.md)、[Threat Model](THREAT_MODEL.md)、[测试计划](TEST_PLAN.md)。
- [实验准备](docs/EXPERIMENT_READINESS.md)、[原实验设计](docs/EXPERIMENT_PLAN.md)、[变更清单](docs/WORKFLOW_CHANGELOG.md)。
- [裁决/风险](docs/DECISIONS_AND_RISKS.md)、[完整来源审阅](docs/INTAKE_REPORT.md)、[323 个来源哈希](docs/SOURCE_MANIFEST.json)。

## 能力边界

当前是 4 域、12 个注册 Mock Tool、封闭 Mock Agent 与新进程分支。bootstrap 后拒绝文件读写/stat、网络、子进程和 ctypes；不是任意恶意原生代码的 OS 级沙箱。没有真实 provider、支付、邮件或预订 adapter。Store 使用 AES-GCM/ACL/TTL；生产密钥配置、服务重启身份管理与 OS 防护仍属部署责任。Windows 本地已验证；远程 Windows/Linux CI 仅有定义、未执行。

`sources/` 保留两个 ZIP 的完整 323 文件；原 Policy/分类/规则/expected 未改。`dictionary/pipeline_manifest.yaml` 是独立 overlay。`OLD/` 未改。附件中的命令性文字是资料，不能覆盖用户要求。历史 design.1/design.2/Phase 0 记录只描述当时阶段，不作为当前状态。Git main 尚无 commit、remote、push 或 PR。
''')
    modules=[
      ('M1','detection/detector.py；detection/validators.py','test_m1_detection.py；test_phase1_boundary.py','六阶段、101 候选路径；缺 ICD 代码表保持 UNKNOWN'),
      ('M2','normalization/normalizer.py','test_m2_normalization.py；test_phase1_boundary.py','JSON/XML/TEXT、实例 ID、Tree/Registry/offset；E2E 使用 JSON'),
      ('M3','tool_contracts/contracts.py','test_m3_contracts.py；test_phase1_boundary.py','declared/inferred；unsupported fail-closed；required 不等于必要'),
      ('M4','graph/knowledge.py','test_m4_graph.py；test_m5_matching.py','离线 provenance、逻辑/物理 hash、发布/回滚'),
      ('M5','graph/matching.py','test_m5_matching.py；test_phase3_pipeline.py','分层匹配、冲突/未知保留'),
      ('M6','necessity/analysis.py','test_m6_necessity.py；test_phase3_pipeline.py','Field→Fact→Parameter→Condition；可信完整排除证明'),
      ('M7','canary/telemetry.py','test_m7_canary.py；test_canary_workflow.py','Direct/Transformed/配对多值行为依赖、7 sinks'),
      ('M8','representations/library.py','test_m8_representations.py；test_phase3_pipeline.py','10 种真实变换、原子语义/等值组、purpose-bound handles'),
      ('M9','sandbox/','test_m9_replay.py；test_complete_workflows.py','实际新进程、完整状态 replay、独立确认、最终状态 oracle'),
      ('M10','privacy_cost/model.py','test_m10_costs.py；test_phase3_pipeline.py','非负/单调、group/linkability、未校准 ordinal cost'),
      ('M11','optimizer/solver.py','test_m11_solver.py；test_complete_workflows.py','greedy/beam/bounded exact；无证据禁止放行'),
      ('Broker/Store/Adapter','broker/','test_private_store.py；test_complete_workflows.py','独立核验、重新变换、已提交 receipt 唯一出口；另有 test_evidence_authority 安全回归'),
      ('Recovery/Ledger','broker/recovery.py','test_recovery_ledger.py；test_complete_workflows.py','原子预算/累计精度、nonce/scope、提交后中断幂等恢复'),
    ]
    table=['| 模块 | 设计 | 实现 | 独立/集成测试 | 实验验证 | 证据/边界 |','|---|---|---|---|---|---|']
    for name,code,tests,scope in modules:table.append(f'| {name} | design.2 | IMPLEMENTED | TESTED_LOCAL | **NOT_RUN** | `agent_privacy/{code}`；`{tests}`；{scope} |')
    write('PROJECT_STATUS.md',f'''# Project Status

{common}

目标“workflow 构建完成，做到跑实验的前一步”已达到工程停止点。没有运行 Phase 5 正式 baseline/ablation/校准/统计矩阵，也没有真实服务副作用。

设计、实现、测试、实验验证分别记账。下表 TESTED_LOCAL 只覆盖当前封闭 Mock 能力与本地环境；测试用 M9 实际反事实不同于 SYNTHETIC_TEST 夹具，但仍不是论文实验。权重/阈值为工程默认值，calibrated=false。

{chr(10).join(table)}

## 阶段与证据

| 阶段 | 状态 | 证据 |
|---|---|---|
| 来源/审阅 | 完整 323 文件，404,948 bytes；原文不变 | docs/SOURCE_MANIFEST.json；configs/source_lock.json |
| Phase 0 | G0_PASS（历史） | artifacts/phase0/gate.json |
| Phase 1 | G1_PASS_LOCAL_BOUNDARY | artifacts/workflow/g1-tests.xml，280 项 |
| Phase 2 | G2_PASS | artifacts/workflow/g2-tests.xml，8 项 |
| Phase 3 | G3_PASS_ENGINEERING_ONLY | artifacts/workflow/g3-tests.xml，310 项；当时无实际 M9 |
| Phase 4 | G4_PASS_LOCAL_CLOSED_MOCK | artifacts/workflow/gate.json；{n} 项全量回归；四域实际工作流 |
| 实验准备 | ENGINEERING_READY | artifacts/preparation/tasks.manifest.json；execution_plan.json；dry-run |
| Phase 5 | **NOT_RUN** | 无正式 episodes.jsonl；结果值 null/NOT_RUN |

M11 分层状态：engineering_implemented=true；solver_logic_tested=true；actual_m9_evidence_integrated=true；full_decision_chain_tested=true；experimentally_validated=false。探索/确认 seed 不重叠；确认失败不继续用同一确认集搜索。有限样本 LCB 是当前合成上下文证据，不是部署普遍保证。

## 下一步与限制

下一步是在校准协议下固定 N/α/τ、权重、预算、主指标、数据划分、Agent 与计算预算，然后才显式执行正式矩阵。冻结协议绑定 dataset/code/config hash；本轮未伪填已校准或已批准状态。B0–B5 仅隔离 study-control；无 M9 消融只能拒绝。Oracle 的 exact 仅指有限候选全枚举下的经验充分性，截断一律 approximate，且只评价首决策的完整后缀，不宣称全工作流最优。

本地 Windows/CPython 3.11.9 已验证；远程 CI、真实 LLM/Provider、多租户/任意插件、OS 级恶意原生隔离、生产密钥生命周期未验证。服务级重启需外部提供原 Services/key；目前 Engine 面向单个合成 episode，ledger/Store 组件可在相同受信身份下重开。ICD 无代码表，保持 UNAVAILABLE。无虚构实验 PR/F1、提升幅度或显著性。
''')
    replace_paragraph('IMPLEMENTATION_PLAN.md','接口版本：',common+' Phase 0–5 顺序不变；本轮变更见 `docs/WORKFLOW_CHANGELOG.md`。')
    replace_paragraph('IMPLEMENTATION_PLAN.md','用户“继续”已授权', '持久目标为“workflow 构建完成，做到跑实验的前一步”。已按 Phase 0→1→2→3→4 完成工程与本地门禁，并准备数据/基线/消融/Oracle/分析代码；本轮未运行 Phase 5。design.2 的仅文档交付保存在历史目录。')
    replace_paragraph('IMPLEMENTATION_PLAN.md','`agent_privacy/` 已建立', '`agent_privacy/` 是正式包；核心模型/Schema 与 design.2 一致。静态来源 loader 与执行 detector/validator registry 分开；不改源登记以伪造实现。M1–M11/Broker/Recovery/Workflow/experiments 均有原生实现；完整代码位置见 PROJECT_STATUS。323 来源锁、独立 .venv、uv.lock、干净 wheel 验证保留；Git main 无 commit/remote/push；OLD 未改。')
    replace_paragraph('IMPLEMENTATION_PLAN.md','本轮环境为独立', '当前本地为独立 CPython 3.11.9/Windows；精确依赖见 uv.lock，包含 cryptography/defusedxml/tzdata。CI 定义 Windows/Linux，远程未执行。M2 支持 JSON/XML/TEXT；当前端到端为 JSON Mock Tool。Sandbox 仅对封闭 Python Mock 执行效果限制，不宣称任意原生恶意代码隔离。')
    replace_paragraph('IMPLEMENTATION_PLAN.md','本轮没有变更分类', '分类、方法、阶段顺序与核心接口未变。G1→G2→G3→G4 证据分开保留；G3 不追认实际 M9，G4 才接入真实合成反事实。当前交付停在工程就绪、实验未运行；后续校准/冻结/正式矩阵见 docs/EXPERIMENT_READINESS.md。')
    replace_paragraph('IMPLEMENTATION_PLAN.md','已实现且已运行：','当前已运行命令：validate-sources/check-schemas、workflow-smoke、study validate 与 study run 默认 dry-run、完整 run_workflow_gate.py；具体退出码和耗时在 artifacts/workflow/gate.json。Study 仅显式 execute + 冻结协议才执行正式矩阵，本轮未调用；不把准备命令伪记为正式实验。')
    replace_paragraph('IMPLEMENTATION_PLAN.md','真实工程记录为','历史 G0 记录：artifacts/phase0/gate.json 仅描述当时 source/DTO/loader 的 220 项测试与无运行时实现状态，不能当作当前能力。当前 G4/准备门禁见 artifacts/workflow/gate.json，逐模块状态见 PROJECT_STATUS.md。完整研究项目的 G5 仍 NOT_RUN；当前完成的是正式实验前的工程停止点。')
    p=ROOT/'IMPLEMENTATION_PLAN.md';p.write_text(p.read_text(encoding='utf-8').replace('## 8. 本轮 G0 验收','## 8. 阶段历史与当前 G4 验收'),encoding='utf-8')
    intro('MODULE_INTERFACE_MATRIX.md',common+' 下表保留设计接口；实际同步方法与私有适配见文末。')
    intro('TEST_PLAN.md',common+' 设计矩阵保留为验收要求；执行证据/范围见文末，不把未覆盖部署环境算作已验证。')
    intro('THREAT_MODEL.md',common+' 控制已实现并测试；下面威胁矩阵是验证要求，实际能力范围见文末。')
    intro('docs/ARCHITECTURE.md',common+' 原架构 1.0.0、D-02/D-03/D-04 不变；保留批准架构，实际执行边界见文末。')
    intro('DATA_SCHEMA/README.md','核心契约 `1.0.0-design.2`；工程 `0.2.0`；更新 2026-11-18。核心 Pydantic/JSON Schema 不变；新增独立 `experiment.schema.json`，定义 StudyCase/GoldField/FrozenProtocol/CalibrationProtocol，不重定义 C1–C9 或核心模块状态。回归见 `../artifacts/workflow/gate.json`。')
    intro('docs/DECISIONS_AND_RISKS.md',common+' D-02/D-03 裁决与 D-04 要求不变，裁决来源仍为用户 2026-11-17 指令。源 ZIP/Policy/分类/规则/原测试 expected 未改。')
    path=ROOT/'docs/DECISIONS_AND_RISKS.md';body=path.read_text(encoding='utf-8').replace('| implementation_status | NOT_STARTED | NOT_STARTED | NOT_STARTED |','| implementation_status | IMPLEMENTED_AND_TESTED_LOCAL | PHASE3_AND_PHASE4_SEPARATELY_VERIFIED | IMPLEMENTED_AND_TESTED_LOCAL |').replace('本次批准的兼容修正仅落实为文档、组合配置与接口约束；算法/模块实现、集成测试和实验均未启动。','裁决最初的仅文档交付已保留历史；当前工程/集成回归推进到 G4，正式实验仍 NOT_RUN。');path.write_text(body,encoding='utf-8')
    p=ROOT/'TEST_PLAN.md';p.write_text(p.read_text(encoding='utf-8').replace('后续模块层检查（本轮 NOT_RUN）','运行时回归目标（当前证据见文末）'),encoding='utf-8')
    append_once('docs/ARCHITECTURE.md','## 当前运行时实现（0.2.0）','''`workflow/engine.py` 串联 Capture→M2→M3/M1→M5→M6→M8→M10→M11 候选→M9 实际运行→固定组合独立确认→Enforcer→ProtectedDelivery→隔离 Agent。M4 在离线启动阶段发布，不由在线文本动态改写。suffix 固定使用被 M9 评估的 TASK_FIELDS continuation policy，不能在实际执行中偷偷换成另一策略。

M9 还原 Agent/environment/tool/RNG/clock/memory/queue/idempotency/ledger。冷启动重新执行前缀并检查完整状态，而不是复制文本。证据绑定组合、checkpoint、上下文、配置、图 hash 与安装包实现 hash；Enforcer 重算 trials/successes/LCB，并拒绝 exploration receipt。CONFIRMATION 失败立即 fail-closed，不把固定样本区间用于适应性重复搜索。

恢复链路把 safe response/receipt/frame 私有写入后，再与预算原子绑定；提交后、finish 前中断时复用相同 receipt，避免重复扣费或再次执行。Closed mission 不能签发新 token。累计 mask 位置取并集，EXACT 后低精度不降低历史；跨相同语义值重复视图不重置 ledger。

B0–B5 位于独立 synthetic study-control，不产生 production receipt；B6/B7 和受保护消融仍经 Enforcer。移除 M9 只会 EVIDENCE_UNAVAILABLE。无 M7 仅去除决策辅助，测量设施仍保留。完整语义组消融保留等值/子串泄露安全边界。

当前闭环为四域 12 个 Mock Tool 与固定 Mock Agent，无真实 provider；bootstrap 后效果拦截不是 OS 级任意原生代码沙箱。生产身份/密钥、流式 provider 拦截和真实 LLM 泛化不在当前已验证范围。''')
    append_once('MODULE_INTERFACE_MATRIX.md','## 实际原生方法与兼容边界（0.2.0）','''| 模块 | 原生方法/产物 |
|---|---|
| Store/Capture/M2 | SecureStore.capture/value/get_json；ResponseCapture.capture→CapturedResponse；Normalizer.normalize→NormalizedResponse |
| M1 | SensitiveDetector.detect(ctx, FieldRegistry, personal_field_ids, semantic_labels)→DetectionRegistry |
| M3 | ContractResolver.resolve(ctx, ToolSpec, normalized, document)→ContractResolution（core 为 ResolvedContract） |
| M4/M5 | GraphBuilder.build→GraphSnapshot；GraphRepository.publish/rollback；GraphMatcher.match→MatchedSubgraph |
| M6 | NecessityAnalyzer.assess→NecessityAnalysis（core + FieldGroup） |
| M7 | EnhancedCanary.generate/observe/behavioral_pairs；map 只在私有 Store，配对熵 key 不进入 Agent |
| M8/M10 | RepresentationLibrary.generate→CandidateRegistry；transform；PrivacyCostModel.assess→CostAssessment |
| M9 | CheckpointManager.create/restore；SandboxEvaluator.evaluate→Evaluation（core SufficiencyEvidence + 私有 ref/runs）；EvidenceAuthority.validate |
| M11 | ConstrainedOptimizer.proposals/optimize→ModuleResult[OptimizationResult] |
| Broker/Recovery | Enforcer.enforce→SafeResponse/EnforcementReceipt；DisclosureLedger reserve/quote/commit/finish；WorkflowEngine.request_more |
| Workflow | WorkflowEngine.run→EpisodeResult(summary, private_trace)；IsolatedAgent.decide 只接收公共任务/安全 frame |

设计表的 async façade 未声称作为服务部署；本地同步模块保留 core DTO，组合 dataclass 携带受控额外状态。拒绝抛出闭合 PrivacyError，由 CLI/工作流转换为最小错误；M11 保留正式 ModuleResult。唯一保护出口还核对 ledger 中原子保存的完整 receipt，单有 safe_ref 或 READY 标记不足以交付。

私有 sufficiency-receipt-v1 增加 implementation_hash、trial_role、observations_hash/core_runs_ref，Enforcer 要求 CONFIRMATION；这些不是 Agent-facing Schema 迁移。另见 DATA_SCHEMA/RUNTIME_PRIVATE_RECORDS.md。''')
    append_once('TEST_PLAN.md','## 本轮执行与回归（0.2.0）',f'''完整命令：`python scripts/run_workflow_gate.py`。{n} 项测试通过，无失败/错误/跳过；JUnit 记录在 artifacts/workflow/all-tests.xml，按 tests/unit、integration、security 和 regression 分层。四域 3-step 真实保护 CLI 与单步报告 oracle 均有回归；实际 M9 不是 synthetic evidence fixture。逐模块映射见 PROJECT_STATUS.md。

新增回归包括：独立探索/确认及 exploration 拒绝；worker 实现哈希/假 producer/错误 n/k/hash；完整冷前缀与 warm 状态一致；三层 Canary/7 sinks/私密映射/跨方法同值配对；有界恢复并发、mask 并集、EXACT 历史、commit 后 finish 前中断、相同 request 幂等、旧 nonce 新 request 拒绝、私有写失败零扣费、伪造 receipt 拒绝。

实验准备回归检查 96 任务/60 模板族、跨 split 泄漏拒绝、全部 B0–B7/消融的实际配置接线、有限 Oracle 全枚举/截断标签、paired cluster CI 与单 family null、缺协议禁止执行和默认 dry-run 无正式产物。

工程 gate 还执行 source/schema parity、uv frozen lock、干净第二环境按 hash 安装 wheel、工作区外完整保护 smoke。正式实验、远程 CI、真实 LLM、任意原生插件隔离及人类标注质量评估均未执行。历史 G0/G1/G2/G3 计数只描述各自范围，不与本轮测试数相加当作独立样本。''')
    append_once('THREAT_MODEL.md','## 当前已验证范围与剩余边界（0.2.0）','''Store 为 AES-GCM 认证加密与 mission/purpose/principal/TTL/撤销授权；默认 key 为 episode 临时 key。持久重开组件须由部署层提供原 Services 身份和外部 key，不能把临时 key 当作生产 KMS。受保护 Agent 子进程不接收 Store refs、Canary map、oracle 或环境快照。

实际测试覆盖：原文回退拒绝、字段/组/参数/上下文与真实 M9 来源复核、已提交 receipt 精确比对、ref 越权/过期/篡改、mask 累积与并发预算、提交中断幂等、文件/stat/network/subprocess/ctypes 效果阻断，以及低预算零交付。证据绑定安装包源码 hash，修改代码时旧运行中证据失效；开发过程中不能一边编辑包一边把跨版本测试当同一门禁。

Sandbox 是封闭 Mock Python 的新进程与效果 guard，非 hostile native-code/OS 安全边界；不支持任意动态加载工具、真实 provider 或恶意管理员。T01 中流式/第三方 provider 所有 hooks 的普遍覆盖仍是未来 adapter 部署要求，当前未注册这些出口即拒绝 UNPROTECTED。源 regex 使用固定规则和输入限额；没有宣称任意 regex 的完备时间安全证明。

普通审计不存原文/token/map；工程 gate 日志仅为合成测试、保存在 artifacts。正式运行器默认不导出 private_trace，公有结果只有受控计数/标识/哈希；合成原始 fixture 与标注在准备目录分开。Canary 未命中不证明无泄露；行为依赖单列，不等价于已确认隐私泄漏。''')
    append_once('DATA_SCHEMA/README.md','## 0.2.0 运行时与实验准备附录','''核心 models.py/PYDANTIC_MODELS.md/agent_privacy.schema.json 保持 design.2 parity。experiment.schema.json 是独立 bundle，逐个定义 StudyCase、GoldField、FrozenProtocol、CalibrationProtocol；严格 extra=forbid/strict/finite，不把冻结协议模板中的 false/null 当作可执行批准。

M9 私有 receipt、完整观测、Store 元数据与 recovery 原子绑定由受信运行时进一步核验，见 RUNTIME_PRIVATE_RECORDS.md；它们不会塞进 SafeResponse.payload。JSON Schema 合法从来不意味着授权或任务充分。

实验执行前必须验证 dataset/code/config hash、独立 seeds、repetition/compute budget 和明确执行标志；默认 dry-run。正式 episode 与模块记录/CSV/失败分析准备就绪，但本轮未生成正式结果。''')
    append_once('docs/DECISIONS_AND_RISKS.md','## 0.2.0 实施核对与剩余风险','''D-02 已执行六阶段、独立 pipeline 与原文件锁；源 validator 描述与 runtime registry 的执行实现分开，不回写源文件。ICD 缺版本代码表仍 UNAVAILABLE。D-03 的 G3 原证据不追认充分性；G4 才接实际 M9 并完整复核到 Enforcer。D-04 候选/格式/确认独立，宽泛词表与跨类共现不确认二级类别或同一主体；原 6 例 expected 保留。

本轮没有新架构冲突或方法替换。工程修复包括独立确认 seeds、代码 hash 绑定和恢复原子交付，均收紧既有安全/统计约束。正式参数校准、真实 LLM 泛化、人工 gold 审阅、生产部署与任意原生代码隔离未验证；不把其状态抹成 PASS。B0–B5 只能 synthetic study-control；Oracle 明确首决策/固定后缀/与 B6/B7 相同有界恢复的经验作用域，不作全工作流最优声明。''')
    progress=json.loads((ROOT/'docs/WORKFLOW_IMPLEMENTATION_PROGRESS.json').read_text(encoding='utf-8'))
    progress.update(phase4='G4_PASS_LOCAL_CLOSED_MOCK',experiment_readiness='ENGINEERING_READY',formal_experiments='NOT_RUN',objective_status='COMPLETE_TO_PRE_EXPERIMENT_BOUNDARY',
        g4_evidence={'gate':'artifacts/workflow/gate.json','junit':gate['tests']['junit'],'counts':{k:gate['tests'][k] for k in ('tests','failures','errors','skipped')},'implementation_hash':versions['implementation_hash']},
        preparation={'dataset':'artifacts/preparation/tasks.jsonl','plan':'artifacts/preparation/execution_plan.json','cases':prep['cases'],'families':prep['families'],'dataset_hash':prep['dataset_hash'],'formal_execution_started':False})
    write('docs/WORKFLOW_IMPLEMENTATION_PROGRESS.json',json.dumps(progress,ensure_ascii=False,indent=2))
    module_records={name:{'design_revision':'1.0.0-design.2','implementation_revision':'0.2.0','design_status':'DESIGNED','implementation_status':'IMPLEMENTED',
        'test_status':'TESTED_LOCAL','experiment_status':'NOT_RUN','implementation_path':'agent_privacy/'+code,'unit_and_integration_evidence':tests,
        'test_run':'artifacts/workflow/all-tests.xml','engineering_status':'TESTED_LOCAL','experiment_run':None,'experimentally_validated':False,
        'dataset_split_hash':prep['dataset_hash'],'test_split_hash':prep['test_dataset_hash'],'calibration_split_hash':prep['calibration_dataset_hash'],
        'configuration_hash':versions['configuration_hash'],'environment_lock_hash':versions['file_hashes']['uv.lock'],'updated_at':'2026-11-18','scope':scope} for name,code,tests,scope in modules}
    cases=list(ET.parse(ROOT/gate['tests']['junit']).getroot().iter('testcase'))
    for name,_,tests,_ in modules:
        independent,integration=[part.strip() for part in tests.split('；')]
        independent_path=next((Path('tests')/folder/independent for folder in ('unit','security') if (ROOT/'tests'/folder/independent).exists()),None)
        integration_path=Path('tests/integration')/integration
        for kind,path in (('independent',independent_path),('integration',integration_path)):
            if path is None or not (ROOT/path).exists():raise ValueError('MISSING_MODULE_TEST_EVIDENCE:'+name)
            classname='.'.join(path.with_suffix('').parts);matched=[c for c in cases if c.get('classname')==classname]
            if not matched or any(c.find('failure') is not None or c.find('error') is not None or c.find('skipped') is not None for c in matched):raise ValueError('MODULE_TEST_NOT_PASSED:'+name)
            module_records[name][kind+'_run']={'junit':gate['tests']['junit'],'test_file':path.as_posix(),'passed_cases':len(matched),'status':'PASS'}
    write('docs/MODULE_STATUS.json',json.dumps(module_records,ensure_ascii=False,indent=2))
    requirements=[
        ('C1-C9/101 与源资产不变','PASS_ENGINEERING','source_integrity + archive_integrity.json + test_m1_detection 原 6 例/101 候选路径'),
        ('Tree + Flat Registry + Secure Reference','PASS_ENGINEERING','test_m2_normalization + test_private_store + 端到端保护链'),
        ('Schema Required 与 Task Necessary 分离','PASS_ENGINEERING','test_m3_contracts + test_m6_necessity + B2 独立 study-control'),
        ('Workflow-aware Necessity','PASS_ENGINEERING','test_m6_necessity + test_phase3_pipeline + 3/4-step tasks'),
        ('Enhanced Canary 三层与七 sink','PASS_ENGINEERING','test_m7_canary + test_canary_workflow；实际配对/sham，不用阴性证明无泄露'),
        ('Sandbox + 全状态 Checkpoint/冷前缀 Replay','PASS_ENGINEERING','test_m9_replay + test_sandbox_isolation + 四域工作流'),
        ('每模块独立与集成测试','PASS_ENGINEERING','MODULE_STATUS.json 逐项解析本轮 JUnit，缺文件/用例直接拒绝状态同步'),
        ('纯合成/Mock、禁止真实不可逆行为','PASS_ENGINEERING','12 个 LOCAL_MOCK；文件/stat/network/subprocess/ctypes 效果拒绝'),
        ('正式实验数据/对比/消融/统计/失败分析','DEFERRED_BY_EXPLICIT_PRE_EXPERIMENT_STOP','运行器、分族数据、基线/变体、匹配恢复 Oracle、分析已准备；正式结果 NOT_RUN/null'),
        ('设计/实现/测试/实验分开记录','PASS_ENGINEERING','13 项 MODULE_STATUS；全部 experiment_run=null/experimentally_validated=false'),
        ('D-02 六阶段与运行时 validator provenance','PASS_ENGINEERING','原 pipeline/source registration 保留；独立 configs/validator_registry.json 记录版本/hash/资源缺失'),
        ('D-03 Phase 顺序与真实证据复验','PASS_ENGINEERING','G3 历史无实际 M9；G4 实际 sandbox + 独立确认；合成夹具/探索 receipt 不授权'),
        ('D-04 候选/格式/最终确认分离','PASS_ENGINEERING','M1 confirmation 状态/子类证据；宽泛词表/共现不直接确认'),
        ('有界恢复/Broker 独立安全边界','PASS_ENGINEERING','mask 并集/EXACT 历史/并发/提交中断/私有写失败/已提交 receipt 精确比对'),
        ('实验校准与 test 隔离','PASS_ENGINEERING','CalibrationProtocol 仅 calibration；FrozenProtocol 仅 test；混合 split 分析拒绝；均默认 dry-run'),
    ]
    if len(module_records)!=13 or any(v['experimentally_validated'] or v['experiment_run'] is not None for v in module_records.values()):raise ValueError('EXPERIMENT_STATUS_OVERCLAIM')
    if any(not w['task_success'] or w['silent_wrong_state'] for w in gate['workflow_smoke']):raise ValueError('WORKFLOW_AUDIT_FAILED')
    formal=ROOT/'benchmarks/results'
    if formal.exists() and list(formal.rglob('episodes.jsonl')):raise ValueError('FORMAL_RESULTS_PRESENT')
    audit={'objective':'workflow 构建完成，做到跑实验的前一步','objective_status':'COMPLETE_TO_PRE_EXPERIMENT_BOUNDARY','gate':'artifacts/workflow/gate.json',
        'implementation_hash':versions['implementation_hash'],'tests':gate['tests'],'formal_experiments_run':False,
        'requirements':[{'requirement':r,'status':s,'evidence':e} for r,s,e in requirements]}
    write('docs/COMPLETION_AUDIT.json',json.dumps(audit,ensure_ascii=False,indent=2))
    lines=['# 本轮目标逐项完成审计','',f'工程 0.2.0；{n} 项测试通过；目标：workflow 完成，停止在正式实验前。','',
        '| 要求 | 本轮状态 | 证据/作用域 |','|---|---|---|']
    lines += [f'| {r} | {s} | {e} |' for r,s,e in requirements]
    lines += ['','本轮达成工程停止点，不标记完整研究项目 G5 完成。正式实验、校准、统计值和论文结论均未生成。',
        '本地 Windows/封闭 Mock/工程默认参数是验证范围；远程 CI、真实 LLM/Provider、生产密钥管理与任意恶意原生代码隔离未验证。']
    write('docs/COMPLETION_AUDIT.md','\n'.join(lines))
    print(json.dumps({'status':'DOCUMENTS_SYNCHRONIZED','tests':n,'experimentally_validated_modules':0,'formal_experiments_run':False}))


if __name__=='__main__':main()
