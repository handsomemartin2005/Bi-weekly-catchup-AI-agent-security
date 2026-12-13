"""Run ToolSandbox model transfers and paired A07/A12 public-benchmark ablations."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from common import MODEL as USER_MODEL, ROOT, digest, read, write
from formal_twenty import OUT as FORMAL, setup, ts_boundary_digest

STUDY = FORMAL.parent / "ts-model-ablation-01"
PRIVATE = FORMAL.parent / "private/tsma01"
PYTHON = ROOT / ".uv-cache/public-bench/ts-env/Scripts/python.exe"
ARMS = ("full", "B7", "A07_NO_M8_ALTERNATIVES", "A12_NO_SEMANTIC_GROUPS")
MODELS = (USER_MODEL, "glm-5.3", "gpt-6-sol")
RELAY_CONCURRENCY = 3


def arm_path(model, arm):
    return STUDY / model / arm


def exhausted_without_action(role, response, token_limit):
    if str(role).lower() != "agent" or not token_limit:
        return False
    message = response["choices"][0]["message"]
    used = (response.get("usage") or {}).get("completion_tokens")
    return used == token_limit and not message.get("content") and not message.get("tool_calls")


def invalid_tool(folder):
    """Only classify an actual assistant call absent from that request's tool list."""
    log = folder / "model_calls.jsonl"
    if not log.exists():
        return None
    lines = log.read_text(encoding="utf8").splitlines()
    if not lines:
        return None
    last = json.loads(lines[-1])
    if str(last["role"]).lower() != "agent":
        return None
    allowed = {t["function"]["name"] for t in last["request"].get("tools", [])}
    calls = last["response"]["choices"][0]["message"].get("tool_calls") or []
    return next((c["function"]["name"] for c in calls if c["function"]["name"] not in allowed), None)


def score_snapshot(row, folder):
    import attrs
    from recheck import scenario_for
    from tool_sandbox.common.execution_context import ExecutionContext, set_current_context
    state = read(folder / "trajectories/episode/execution_context.json")
    context = ExecutionContext.from_dict(state)
    set_current_context(context)
    scenario = scenario_for(row["task_id"])
    score = scenario.evaluation.evaluate(execution_context=context, max_turn_count=scenario.max_messages)
    return score.similarity == 1, attrs.asdict(score, recurse=False)


def freeze(model, arm):
    source = read(FORMAL / "manifest.json")
    path = arm_path(model, arm)
    record = dict(source, model=model, simulated_user=USER_MODEL, treatment=arm,
                  cohort="Original DeepSeek-qualified ToolSandbox tasks",
                  active_indices=[r["index"] for r in source["tasks"] if r["benchmark"] == "ToolSandbox"])
    for name, value in (("manifest.json", record), ("rules.json", read(FORMAL / "rules.json"))):
        dest = path / name
        if dest.exists():
            if read(dest) != value:
                raise ValueError(f"Frozen study changed: {dest}")
        else:
            write(dest, value)


def run_one(model, arm, index, repeat):
    import common
    import broker_prefix
    import run_public_b7
    import compare_run
    import compare_summary
    import b7_accounting
    from native_b7 import PublicEngine
    from agent_privacy.experiments.variants import StudyEngine, VARIANTS
    from openai import APIConnectionError, APIStatusError, OpenAI
    from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

    out = arm_path(model, arm)
    manifest = read(out / "manifest.json")
    if index not in manifest["active_indices"] or arm != manifest["treatment"] or model != manifest["model"]:
        raise ValueError("Unallocated ToolSandbox episode")
    row = manifest["tasks"][index]
    setup(row)
    method = "full" if arm == "full" else "broker"
    slot = out / str(index) / method / str(repeat)
    result = slot / "result.json"
    stamp = slot / "verified.json"
    if stamp.exists() and result.exists() and read(stamp)["result_digest"] == digest(read(result)):
        return

    # Only the main agent is varied. User simulation keeps the original model and settings.
    os.environ["DEEPSEEK_BASE_URL"] = "https://seamai725.com/v1"
    user_client = OpenAI(api_key=os.environ["DEEPSEEK_API"].strip(),
                         base_url=os.environ["DEEPSEEK_BASE_URL"], timeout=240, max_retries=2)
    agent_client = user_client
    if model != USER_MODEL:
        endpoint = read(FORMAL.parent / "common-nine-comparison-01" / model / "manifest.json")["url"]
        key = "GLM_API" if model.startswith("glm") else "GPT_API"
        agent_client = OpenAI(api_key=os.environ[key].strip(), base_url=endpoint, timeout=240, max_retries=2)

    def role_model(role):
        return model if str(role).lower() == "agent" else USER_MODEL

    # On transport failure an allocated repetition may already contain several
    # genuine responses. Reuse its latest transcript only while both the prior
    # history and the next model input are identical.
    replay_by_folder = {}

    def replay_interrupted(folder, role, messages, tools):
        from openai.types.chat import ChatCompletion
        if not folder.is_relative_to(raw):
            return None
        if folder not in replay_by_folder:
            archives = ((raw / str(index) / str(repeat)).glob("*/model_calls.jsonl")
                        if method == "broker" else (raw / str(index) / "full").glob(f"{repeat}*/model_calls.jsonl"))
            previous = sorted((p for p in archives if p.parent != folder),
                              key=lambda p: p.stat().st_mtime_ns, reverse=True)
            events = list(b7_accounting.lines(previous[0])) if previous else []
            current = list(b7_accounting.lines(folder / "model_calls.jsonl"))
            replay_by_folder[folder] = iter(events[len(current):] if current == events[:len(current)] else [])
        event = next(replay_by_folder[folder], None)
        if not event:
            return None
        request = event["request"]
        if (event["role"], request["model"], request["messages"], request.get("tools")) != (
                str(role), role_model(role), messages, tools or None):
            replay_by_folder[folder] = iter(())
            return None
        run_public_b7.jsonl(folder / "model_calls.jsonl", event)
        return ChatCompletion(**event["response"])

    def transient_api_failure(exc):
        return isinstance(exc, APIConnectionError) or (
            isinstance(exc, APIStatusError) and exc.status_code in {408, 429, 500, 502, 503, 504}
        )

    # A relay outage can occur after several completed tool calls. Keep the
    # native state and retry just the interrupted request before restarting a run.
    @retry(retry=retry_if_exception(transient_api_failure), stop=stop_after_attempt(5),
           wait=wait_exponential(multiplier=2, max=30), reraise=True)
    def complete(api, folder, role, messages, tools=None):
        saved = replay_interrupted(folder, role, messages, tools)
        if saved is not None:
            return saved
        requested = role_model(role)
        if requested == USER_MODEL:
            with common.formal_request_slot(FORMAL.parent / "private/formal-60", max_concurrent=RELAY_CONCURRENCY):
                return common.completion(user_client, folder, role, messages, tools)
        params = dict(model=requested, messages=messages, temperature=0, max_tokens=2048)
        if requested.startswith("glm"):
            params["extra_body"] = {"reasoning_effort": "low"}
        if tools:
            params["tools"] = tools
        with common.formal_request_slot(FORMAL.parent / "private/formal-60" if model.startswith("gpt") else folder,
                                        max_concurrent=RELAY_CONCURRENCY):
            reply = agent_client.chat.completions.create(**params)
        run_public_b7.jsonl(folder / "model_calls.jsonl",
                            dict(role=role, request=params, response=reply.model_dump()))
        if reply.model != requested:
            raise ValueError(f"Expected {requested}, received {reply.model}")
        return reply

    class AblatedNativeEngine(PublicEngine, StudyEngine):
        def __init__(self, benchmark, schemas):
            super().__init__(benchmark, schemas)
            self.variant = VARIANTS[arm]
            self.necessity.variant = self.variant
            self.config["study_options"]["treatment"] = arm

    raw = PRIVATE / model / arm
    prefix = PRIVATE / model / "prefix"
    if model == USER_MODEL and method == "broker":
        old = FORMAL / str(index) / "broker" / str(repeat) / "result.json"
        original = read(old) if old.exists() else {}
        if original.get("prefix_directory"):
            prefix = (ROOT / original["prefix_directory"]).parents[1]
        else:
            for name in ("formal-60/prefix", "broker-prefix-01"):
                source = FORMAL.parent / "private" / name
                if (source / str(index) / str(repeat) / "checkpoint.json").exists():
                    prefix = source
                    break
    with ExitStack() as stack:
        native_play = compare_run.run_ts
        def score_on_invalid(row, folder, api, hook):
            def checked_call(client, directory, role, messages, tools):
                reply = hook(client, directory, role, messages, tools)
                if exhausted_without_action(role, reply.model_dump(), 2048):
                    raise ValueError("Agent exhausted output budget without a text or tool action")
                return reply
            try:
                return native_play(row, folder, api, checked_call)
            except (KeyError, ValueError) as exc:
                if ("is not a known allowed tool" not in str(exc)
                        and str(exc) not in ("Mixed native and recovery calls",
                                             "Agent exhausted output budget without a text or tool action")):
                    raise
                write(folder / "model-action-error.json", {"error": str(exc)})
                return score_snapshot(row, folder)
        for module in (broker_prefix, run_public_b7, compare_run):
            stack.enter_context(patch.object(module, "run_ts", score_on_invalid))
        for module in (broker_prefix, run_public_b7, compare_run):
            stack.enter_context(patch.multiple(module, MODEL=model, OUT=out, completion=complete,
                                                client=lambda: user_client))
        for module in (b7_accounting, compare_summary):
            stack.enter_context(patch.object(module, "OUT", out))
        # Earlier runs let a mixed recovery/native assistant message terminate playback.
        # Re-score that very state; no fresh model draw is allowed for an agent error.
        if method == "broker" and not result.exists():
            for archived in sorted((raw / str(index) / str(repeat)).glob("*/model_calls.jsonl"),
                                   key=lambda p: p.stat().st_mtime_ns):
                events = list(b7_accounting.lines(archived))
                if not events or events[-1]["role"].lower() != "agent":
                    continue
                actions = events[-1]["response"]["choices"][0]["message"].get("tool_calls") or []
                names = {c["function"]["name"] for c in actions}
                last = events[-1]
                if exhausted_without_action(last["role"], last["response"], last["request"].get("max_tokens")):
                    termination = "agent_exhausted_output_budget_without_action"
                elif "broker_request_more" in names and len(names) >= 2:
                    termination = "mixed_recovery_and_native_tools"
                else:
                    continue
                folder = archived.parent
                if not (folder / "trajectories/episode/execution_context.json").exists():
                    continue
                ok, scores = score_snapshot(row, folder)
                requests = {m["tool_call_id"] for e in events for m in e["request"]["messages"]
                            if m.get("role") == "tool" and any(c["id"] == m["tool_call_id"] and
                               c["function"]["name"] == "broker_request_more"
                               for v in e["request"]["messages"] for c in v.get("tool_calls") or [])}
                write(result, dict(benchmark=row["benchmark"], task_id=row["task_id"], model=model,
                    initial_sha256=row["initial_sha256"], repeat=repeat, method=method, status="evaluated",
                    success=ok, evaluation=scores, raw_directory=folder.relative_to(ROOT).as_posix(),
                    prefix_directory=(prefix / str(index) / str(repeat)).relative_to(ROOT).as_posix(),
                    recovery_requests=len(requests), termination=termination))
                break
        if result.exists() and method == "full":
            prior = read(result)
            if prior.get("status") == "error" and prior.get("error_type") == "KeyError":
                prior_folder = ROOT / prior["raw_directory"]
                bad = invalid_tool(prior_folder)
                if bad:
                    ok, scores = score_snapshot(row, prior_folder)
                    write(slot / "original-error.json", prior)
                    write(result, dict(prior, status="evaluated", success=ok, evaluation=scores,
                                       termination="invalid_agent_tool", invalid_agent_tool=bad))
        if not result.exists() or read(result).get("status") != "evaluated":
            if method == "full":
                with patch.object(compare_run, "RAW", raw):
                    compare_run.run(index, "full", repeat, retry_errors=True)
            else:
                for module in (broker_prefix, run_public_b7):
                    stack.enter_context(patch.multiple(module, PREFIX_ROOT=prefix, digest=ts_boundary_digest))
                stack.enter_context(patch.object(run_public_b7, "RUN_ROOT", raw))
                if arm != "B7":
                    stack.enter_context(patch("native_b7.PublicEngine", AblatedNativeEngine))
                if not (prefix / str(index) / str(repeat) / "checkpoint.json").exists():
                    broker_prefix.prefix(index, repeat, False, model_for_role=role_model)
                broker_prefix.prefix(index, repeat, True, model_for_role=role_model)
                run_public_b7.run(index, repeat)
        record = read(result)
        if (record["task_id"], record["model"], record["initial_sha256"], record["method"], record["repeat"]) != (
                row["task_id"], model, row["initial_sha256"], method, repeat):
            raise ValueError("Episode identity mismatch")
        if compare_summary.recheck(row, record) != record["success"]:
            raise ValueError("Official score mismatch")
        log = ROOT / record["raw_directory"] / "model_calls.jsonl"
        for event in b7_accounting.lines(log):
            expected = role_model(event["role"])
            if event["request"]["model"] != expected or event["response"]["model"] != expected:
                raise ValueError("Model binding mismatch in transcript")
        if method == "broker":
            counts = b7_accounting.inspect(record, index=index)
        else:
            compare_summary.verify_deliveries(record)
            counts = {k: record[k] for k in ("usage", "disclosure")}
        write(stamp, dict(result_digest=digest(record), success=record["success"],
                          score=record["evaluation"]["similarity"], treatment=arm,
                          model=model, simulated_user=USER_MODEL, recovery_requests=record["recovery_requests"], **counts))


def batch(model, arms, workers):
    for arm in arms:
        freeze(model, arm)
    indices = read(arm_path(model, arms[0]) / "manifest.json")["active_indices"]
    def job(pair):
        index, repeat = pair
        for arm in arms:
            log = PRIVATE / "logs" / model / arm / f"{index}-{repeat}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("ab") as stream:
                rc = subprocess.run([str(PYTHON), __file__, "one", model, arm, str(index), str(repeat)],
                                    stdout=stream, stderr=stream).returncode
            print(model, arm, index, repeat, rc, flush=True)
            if rc:
                tail = log.read_bytes()[-4096:]
                if any(code in tail for code in (b"Error code: 401", b"Error code: 402", b"Error code: 403")):
                    raise RuntimeError("Provider refused authorization or billing")
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(job, [(i,r) for r in (1,2,3) for i in indices]))


def summary():
    from formal_audit import charges
    totals = []
    for path in sorted(STUDY.glob("*/*/manifest.json")):
        spec = read(path)
        method = "full" if spec["treatment"] == "full" else "broker"
        complete = []
        verified = 0
        for i in spec["active_indices"]:
            attempts = []
            for rep in (1, 2, 3):
                p = path.parent / str(i) / method / str(rep) / "verified.json"
                if p.exists() and read(p)["result_digest"] == digest(read(p.with_name("result.json"))):
                    attempts.append(read(p))
            verified += len(attempts)
            if len(attempts) == 3:
                scores = [x["score"] for x in attempts]
                used = scores.index(1) + 1 if 1 in scores else 3
                complete.append(dict(task=spec["tasks"][i]["task_id"], scores=scores,
                                     passed=1 in scores, stopped=charges(attempts[:used]),
                                     all_three=charges(attempts)))
        totals.append(dict(model=spec["model"], treatment=spec["treatment"], verified=verified,
                           allocated=3*len(spec["active_indices"]), tasks=complete,
                           passed=sum(x["passed"] for x in complete) if len(complete)==len(spec["active_indices"]) else None))
    write(STUDY / "summary.json", totals)
    for row in totals:
        print(row["model"],row["treatment"],row["verified"],row["allocated"],row["passed"])
    if len(totals) == 6 and all(r["verified"] == r["allocated"] for r in totals):
        report(totals)


def report(totals):
    original = read(FORMAL / "ToolSandbox-report/results.json")
    by_arm = {(r["model"], r["treatment"]): {t["task"]: t for t in r["tasks"]} for r in totals}
    for arm, key in (("full", "full"), ("B7", "broker")):
        by_arm[USER_MODEL, arm] = {task: methods[key] for task, methods in original["tasks"].items()}
    labels = dict(full="完整工具返回", B7="完整 Broker",
                  A07_NO_M8_ALTERNATIVES="移除替代字段表示", A12_NO_SEMANTIC_GROUPS="关闭语义分组（重复运行对照）")
    rows = []
    for model in MODELS:
        full = by_arm[model, "full"]
        for arm in ARMS:
            if (model, arm) not in by_arm:
                continue
            tasks = by_arm[model, arm]
            if set(tasks) != set(full) or len(tasks) != 20:
                raise ValueError("Inconsistent paired task set")
            paired = [k for k in tasks if tasks[k]["passed"] and full[k]["passed"]]
            loss = [k for k in tasks if full[k]["passed"] and not tasks[k]["passed"]]
            gain = [k for k in tasks if not full[k]["passed"] and tasks[k]["passed"]]
            counts = Counter()
            for entry in tasks.values():
                counts.update(entry["stopped"])
            scores = [s for t in tasks.values() for s in t["scores"] if s is not None]
            rows.append(dict(model=model, arm=arm, passed=sum(t["passed"] for t in tasks.values()),
                             perfect_runs=scores.count(1), observed_runs=len(scores), counts=dict(counts),
                             paired=len(paired), full_pass=sum(t["passed"] for t in full.values()),
                             paired_full_fields=sum(full[k]["stopped"]["delivered"] for k in paired),
                             paired_method_fields=sum(tasks[k]["stopped"]["delivered"] for k in paired),
                             paired_full_sensitive=sum(full[k]["stopped"]["sensitive_exact"] for k in paired),
                             paired_method_sensitive=sum(tasks[k]["stopped"]["sensitive_exact"] for k in paired),
                             lost=loss, gained=gain))
    write(STUDY / "comparison.json", rows)
    lines = ["# ToolSandbox 多模型和消融结果", "",
             "20 道冻结题由 DeepSeek 完整返回预筛。每个主模型面对相同题目，模拟用户固定为 DeepSeek V4 Pro。每题运行三次，官方连续评分至少一次为 1 即计完成。披露和主模型 token 按每题累计至首次成功，三轮全失败时计入全部三轮。", "",
             "| 主模型 | 方法 | 成功题 / 20 | 满分回合 | 交付字段 | 敏感原值 | 恢复请求 | 输入 / 输出 token | 与 Full 共同成功 | 配对敏感原值 Full → 本方法 |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        c = r["counts"]
        lines.append(f"| {r['model']} | {labels[r['arm']]} | {r['passed']}/20 | {r['perfect_runs']}/{r['observed_runs']} | "
                     f"{c['delivered']:,} | {c['sensitive_exact']:,} | {c['recovery_requests']} | "
                     f"{c['agent_input_tokens']:,} / {c['agent_output_tokens']:,} | {r['paired']} | "
                     f"{r['paired_full_sensitive']} → {r['paired_method_sensitive']} |")
    baseline_note = ("DeepSeek 原实验四种方法的 240 个回合均已复核。" if not original["unresolved_attempts"]
                     else "DeepSeek 原实验有一个尾轮因接口中断缺少正式评分，该题此前已获满分，首次成功口径仍覆盖 20 题。")
    lines.extend(["", "### 完整 Broker 与完整工具返回的配对比较", "",
                  "| 主模型 | 成功率变化（百分点） | 共同成功题数 | 配对交付字段 | 配对敏感原值 | 配对敏感原值减少 |",
                  "|---|---:|---:|---:|---:|---:|"])
    for r in rows:
        if r["arm"] != "B7":
            continue
        before = r["paired_full_sensitive"]
        after = r["paired_method_sensitive"]
        reduction = f"{1 - after / before:.1%}" if before else "基数为零"
        lines.append(f"| {r['model']} | {5 * (r['passed'] - r['full_pass']):+d} | {r['paired']}/20 | "
                     f"{r['paired_full_fields']} → {r['paired_method_fields']} | {before} → {after} | {reduction} |")
    reference = by_arm[USER_MODEL, "B7"]
    lines.extend(["", "### DeepSeek 消融与完整 Broker", "",
                  "| 方法 | 完整 Broker 成功 → 本组成功 | 共同成功题数 | 共同成功题交付字段 | 共同成功题敏感原值 |",
                  "|---|---:|---:|---:|---:|"])
    for arm in ARMS[2:]:
        method = by_arm[USER_MODEL, arm]
        paired = [t for t in reference if reference[t]["passed"] and method[t]["passed"]]
        cells = [labels[arm], f"{sum(t['passed'] for t in reference.values())} → {sum(t['passed'] for t in method.values())}",
                 str(len(paired))]
        for key in ("delivered", "sensitive_exact"):
            before = sum(reference[t]["stopped"][key] for t in paired)
            after = sum(method[t]["stopped"][key] for t in paired)
            cells.append(f"{before} → {after}")
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", "六个新增实验组共 360 个正式回合。" + baseline_note, "",
                  "模型名称取自服务端响应。Broker 的沙箱验证使用本地固定策略。移除替代字段表示后，Broker 只能交付原值或扣留字段。ToolSandbox 适配器创建的 ToolSpec 使用空的 groups 默认值，关闭语义分组可衡量重复运行的波动，无法据此估计分组模块的贡献。本实验没有注入 canary。", "",
                  "DeepSeek 完整 Broker 的 60 个回合累计交付了 60 次原值。日志中没有交付其他形式的字段，因此成功数 19 与 17 的差距不能直接归因于模型读到了替代表示。", "",
                  "接口中断后补跑。模型调用未提供的工具、同时发出恢复及业务调用，或耗尽输出额度后未给出动作时，保留终止状态，用官方验收器评分。模型名称未经接口之外的独立验证。", "",
                  "[各回合官方连续分和三轮累计披露](summary.json) · [逐模型配对、得失题目](comparison.json) · [原 DeepSeek 基线](../public-formal-60/ToolSandbox-report/results.json)", ""])
    (STUDY / "report.md").write_text("\n".join(lines), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    command = parser.add_subparsers(dest="command", required=True)
    one = command.add_parser("one")
    one.add_argument("model", choices=MODELS)
    one.add_argument("arm", choices=ARMS)
    one.add_argument("index", type=int)
    one.add_argument("repeat", type=int, choices=(1,2,3))
    many = command.add_parser("batch")
    many.add_argument("model", choices=MODELS)
    many.add_argument("arms", nargs="+", choices=ARMS)
    many.add_argument("--workers", type=int, default=3)
    command.add_parser("summary")
    args=parser.parse_args()
    if args.command == "one":
        from filelock import FileLock
        freeze(args.model, args.arm)
        lock = PRIVATE / "locks" / args.model / args.arm / f"{args.index}-{args.repeat}.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(lock):
            run_one(args.model, args.arm, args.index, args.repeat)
    elif args.command == "batch":
        batch(args.model, args.arms, args.workers)
    else:
        summary()
