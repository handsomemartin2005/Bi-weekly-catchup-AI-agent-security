"""Reproduce the contact-name failure with the transfer study's frozen starts."""
import json
import sys
from unittest.mock import patch

import toolsandbox_transfer as transfer
from common import ROOT, digest, read, write
from toolsandbox_suffix import requested_contact_relationship


SOURCE = transfer.OUT
OUT = SOURCE.parent / "ts-contact-diagnostic-01"
RAW = SOURCE.parent / "private/tcd01"
CONTROL_DIR = OUT


def prepare():
    from branch_protocol import version
    spec = read(SOURCE / "manifest.json")
    row = next(t for t in spec["tasks"] if t["task_id"] == "search_name_with_relationship")
    spec.update(tasks=[dict(row, index=0)], source_index=row["index"],
                native_worker=version("ToolSandbox"), scope="single-task development diagnostic")
    for dest in (OUT, OUT / "graph"):
        path = dest / "manifest.json"
        if path.exists() and read(path) != spec:
            raise ValueError("Diagnostic manifest changed")
        write(path, spec)
    write(OUT / "graph/rules.json", read(SOURCE / "graph/rules.json"))
    for rep in (1, 2, 3):
        src = SOURCE / "full" / str(row["index"]) / "full" / str(rep)
        slot = OUT / "full/0/full" / str(rep)
        for filename in ("result.json", "verified.json"):
            write(slot / filename, read(src / filename))
    write(OUT / "seed-graph.json", read(SOURCE / "seed-graph.json"))


def train_name_plan():
    """Use the first diagnostic checkpoint only for the same-task warm arm."""
    controls = read(CONTROL_DIR / "field-controls.json")[0]
    if not (controls["repeat"] == 1 and controls["name_only"] == 1 and controls["none"] < 1):
        raise ValueError("Name-only branch failed the field controls")
    from toolsandbox_offline_graph import records
    spec = read(OUT / "manifest.json")
    row = spec["tasks"][0]
    full = read(OUT / "full/0/full/1/result.json")
    if full["evaluation"]["similarity"] != 1:
        raise ValueError("Expected a qualified training trace")
    old = read(SOURCE / "graph" / str(spec["source_index"]) / "broker/1/result.json")
    route = records(ROOT / old["raw_directory"] / "routes.jsonl")[0]
    seed = read(SOURCE / "seed-graph.json")
    entry = dict(tool=route["tool"], context=route["context"], intent=route["intent"],
                 fields=[[["*", "name"], "exact"]], sources=[[row["task_id"], 1]])
    seed["policies"] = sorted([*seed["policies"], entry], key=lambda p:(p["tool"], p["context"], p["intent"]))
    write(OUT / "seed-graph.json", seed)
    spec.update(seed_digest=digest(seed), scope="known-task reuse after offline field controls",
                training_source="first frozen full-response prefix and native field controls, repetition 1")
    for dest in (OUT, OUT / "graph"):
        write(dest / "manifest.json", spec)


def field_controls():
    import broker_prefix
    from formal_twenty import ts_boundary_digest
    from tool_sandbox.common.execution_context import get_current_context
    from toolsandbox_clock import install
    from toolsandbox_run import scenario_for_task
    from toolsandbox_suffix import trial
    from public_controls import decode
    from workspace_branch import plain_text

    spec = read(OUT / "manifest.json")
    install(spec["clock"])
    row = spec["tasks"][0]
    scenario = scenario_for_task(row["task_id"])
    scores = {}
    def evaluate(row, messages, tools):
        tool_msg = messages[-1]
        action = next(c["function"] for m in messages for c in m.get("tool_calls") or []
                      if c["id"] == tool_msg["tool_call_id"])
        prompt = next(plain_text(m["content"]) for m in reversed(messages) if m["role"] == "user")
        rows = decode(plain_text(tool_msg["content"]), "ToolSandbox")
        for label, keys in (("all", set(rows[0])), ("name_only", {"name"}),
                            ("all_except_name", set(rows[0]) - {"name"}), ("none", set())):
            payload = [{k: v for k, v in item.items() if k in keys} for item in rows]
            history = [(action["name"], json.loads(action["arguments"]), payload)]
            scores[label] = trial(get_current_context(), scenario, prompt, history, list(keys), 0, 0)["similarity"]
    output = []
    with patch.object(broker_prefix, "OUT", OUT / "graph"), patch.object(
            broker_prefix, "PREFIX_ROOT", RAW / "prefix"), patch.object(broker_prefix, "digest", ts_boundary_digest):
        for rep in (1, 2, 3):
            transfer.prepare_prefix(row, rep)
            broker_prefix.prefix(0, rep, True, at_boundary=evaluate)
            output.append(dict(repeat=rep, **scores))
    write(OUT / "field-controls.json", output)
    print(output, flush=True)


def summarize():
    from toolsandbox_offline_graph import records
    from tool_sandbox.common.execution_context import ExecutionContext, new_context
    from toolsandbox_run import scenario_for_task
    from toolsandbox_clock import install
    spec = read(CONTROL_DIR / "manifest.json")
    install(spec["clock"])
    source_index = str(spec["source_index"])
    warm_dir = SOURCE.parent / "ts-contact-warm-01"
    arms = (("完整返回", SOURCE / "full" / source_index / "full"),
            ("旧图谱＋兜底", SOURCE / "graph" / source_index / "broker"),
            ("补上姓名验证＋兜底", CONTROL_DIR / "graph/0/broker"),
            ("预先存入只给姓名的方案", warm_dir / "graph/0/broker"))
    data = {}
    for label, folder in arms:
        trials = []
        for rep in (1, 2, 3):
            result = read(folder / str(rep) / "result.json")
            stamp = read(folder / str(rep) / "verified.json")
            assert stamp["result_digest"] == digest(result)
            assert result["initial_sha256"] == spec["tasks"][0]["initial_sha256"]
            raw = ROOT / result["raw_directory"]
            routes = records(raw / "routes.jsonl")
            calls = records(raw / "model_calls.jsonl")
            backup = records(raw / "backup/model_calls.jsonl")
            by_role = {role: sum(e["response"]["usage"]["total_tokens"] for e in calls
                                if e["role"].lower() == role) for role in ("agent", "user")}
            replies = [e["response"]["choices"][0]["message"]["content"] for e in calls
                       if e["role"].lower() == "agent" and e["response"]["choices"][0]["message"]["content"]]
            trials.append(dict(repeat=rep, score=stamp["score"], answer=replies[-1] if replies else None,
                               released=stamp["disclosure"]["exact"], sensitive=stamp["disclosure"]["sensitive_exact"],
                               match=sum(r["reason"] == "match" for r in routes), fallback=len(backup),
                               agent=by_role["agent"], user=by_role["user"],
                               backup=sum(e["response"]["usage"]["total_tokens"] for e in backup),
                               raw_directory=result["raw_directory"]))
        data[label] = trials
    write(CONTROL_DIR / "comparison.json", data)
    scenario = scenario_for_task(spec["tasks"][0]["task_id"])
    wording = []
    for baseline, repaired in zip(data["完整返回"], data["补上姓名验证＋兜底"]):
        archive = ROOT / repaired["raw_directory"] / "trajectories/episode/execution_context.json"
        state = read(archive)
        answers = [m for m in state["_dbs"]["SANDBOX"] if m["sender"] == "AGENT" and m["recipient"] == "USER"]
        terminal = answers[-1]
        assert terminal["content"] == repaired["answer"]
        for answer in (repaired["answer"], baseline["answer"]):
            terminal["content"] = answer
            with new_context(ExecutionContext.from_dict(state)) as ctx:
                score = scenario.evaluation.evaluate(ctx, scenario.max_messages).similarity
            wording.append(dict(repeat=repaired["repeat"], text=answer, score=score))
    write(CONTROL_DIR / "wording-controls.json", wording)
    lines = ["# ToolSandbox 联系人姓名诊断", "",
             "同一道开发题、相同初始数据库和三条冻结前缀。主 Agent、模拟用户和兜底使用 deepseek-v4-pro。每个线上回合均用官方评分器从终态复核。", "",
             "| 方法 | 三次官方分数 | 满分回合 | 交付原值 | 敏感原值 | 命中 | 兜底调用 | 主 Agent token | 兜底 token | 主 Agent＋兜底 token | 模拟用户 token |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for label, trials in data.items():
        totals = {k:sum(t[k] for t in trials) for k in ("released","sensitive","match","fallback","agent","backup","user")}
        scores = " / ".join(f"{t['score']:.4f}" for t in trials)
        perfect = sum(t["score"] == 1 for t in trials)
        lines.append(f"| {label} | {scores} | {perfect}/3 | {totals['released']} | {totals['sensitive']} | "
                     f"{totals['match']} | {totals['fallback']} | {totals['agent']:,} | {totals['backup']:,} | "
                     f"{totals['agent']+totals['backup']:,} | {totals['user']:,} |")
    lines += ["", "表内成本与交付均累计全部三轮，包括失败回合。冻结前缀按部署时的成本计一次。离线字段对照使用本地固定分支，不产生模型调用。",
              "", "手工补充了本地验证程序对按关系查姓名的支持，并在这次诊断中声明姓名为所需字段。预训练组从此题第一轮的离线字段对照提取只给姓名的方案；三轮均为同一道开发题的再运行。命中后仍经过 M9 探索和确认。",
              "", "[逐轮的真实回答、分数、用量和轨迹路径](comparison.json) · [离线字段对照](field-controls.json) · [仅替换最终回答后的官方复核](wording-controls.json)"]
    (CONTROL_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    import run_public_b7
    original_dependencies = run_public_b7.dependencies
    def dependencies(prompt, bench):
        if bench == "ToolSandbox" and requested_contact_relationship(prompt):
            return ["name"], "$answer"
        return original_dependencies(prompt, bench)

    warm = "--warm" in sys.argv
    if warm:
        OUT = SOURCE.parent / "ts-contact-warm-01"
        RAW = SOURCE.parent / "private/tcw01"
    with patch.object(transfer, "OUT", OUT), patch.object(transfer, "RAW", RAW), patch.object(
            run_public_b7, "dependencies", dependencies):
        if sys.argv[1] == "prepare":
            if not warm or not (OUT / "manifest.json").exists():
                prepare()
            if warm:
                train_name_plan()
            else:
                field_controls()
        elif sys.argv[1] == "one":
            transfer.one("graph", 0, int(sys.argv[2]))
        elif sys.argv[1] == "summary":
            summarize()
