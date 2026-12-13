# Phase 0 复现说明

工程版本 `0.1.0`；契约 `1.0.0-design.2`。从工程根运行；需要 agent_privacy、sources、configs、dictionary、tests 和锁文件，不需要 OLD/ 或 Downloads 中的原 ZIP。

## 环境与 G0

使用 uv 0.11.29、CPython 3.11.9。首次同步读取公开包索引；G0 中 lock check 和第二环境安装使用本地缓存及 hash 锁。

```powershell
uv --cache-dir .uv-cache sync --frozen --all-groups
uv --cache-dir .uv-cache run --frozen python scripts/run_phase0_gate.py
```

输出 `artifacts/phase0/gate.json`、JUnit、逐命令日志、带 hash 的 runtime requirements 导出及 wheel。G0 要求零失败/错误/跳过；不启动 Agent 或外部工具端点。

构建后端也进入 dev 锁，wheel 使用 `--no-build-isolation` 在锁定 dev 环境构建。干净第二环境用 `--require-hashes` 安装 runtime requirements，再以 `--no-deps` 安装已记录 hash 的 wheel；去除 PYTHONPATH，并在工作区外运行，排除 editable 安装掩盖。临时环境仅在工程 .uv-cache 内创建、核对路径后清理。

## 静态 CLI

```powershell
uv --cache-dir .uv-cache run --frozen python -m agent_privacy validate-sources
uv --cache-dir .uv-cache run --frozen python -m agent_privacy check-schemas
uv --cache-dir .uv-cache run --frozen python -m agent_privacy export-schemas --output artifacts/phase0/contracts.json
```

PASS_WITH_LIMITATIONS 只表示来源/结构/注册及缺实现的保守处理正确，不代表 detector 可用。下列命令目前应 exit 2、错误码 VALIDATOR_UNRESOLVED：

```powershell
uv --cache-dir .uv-cache run --frozen python -m agent_privacy validate-sources --require-implemented-validators
```

工作区外使用 wheel 时，传 `validate-sources --project-root <工程根>`、`check-schemas --schema <JSON路径>`。不默认搜索用户下载目录。

## 分层测试

```powershell
uv --cache-dir .uv-cache run --frozen pytest tests/unit -q
uv --cache-dir .uv-cache run --frozen pytest tests/security -q
uv --cache-dir .uv-cache run --frozen pytest tests/integration -q
uv --cache-dir .uv-cache run --frozen pytest -m regression -q
```

G0 已运行其并集；分层命令只用于定位，不重复增加“样本量”。contract_cases.json 是合成接口夹具，不是 benchmark；M1 原六例 expected 未改，也未作为检测性能结果执行。

## CI 与历史记录

`.github/workflows/phase0.yml` 固定 action commit、contents 只读权限及 uv/Python，定义 Windows/Linux 同一 G0。`.gitattributes` 将 sources/ 与 docs/history/ 标为 -text，避免 Git checkout 自动换行导致原始字节/hash 改变。当前没有 remote/push，CI 未远程执行；实际记录仅 Windows。

design.1/design.2 旧审阅证据在 docs/history。旧 DESIGN_GATE_PROTOCOL 含“无 runtime 代码”的阶段前提，不用于当前工程验收；当前入口为 scripts/run_phase0_gate.py。
