"""Summarize verified runs at task, repeat and retry-to-first-success levels."""
from collections import Counter, defaultdict

from common import ROOT, MODEL, digest, read, write
from formal_audit import charges
from toolsandbox_formal_graph import ARMS, BASE, REPEATS, family
from toolsandbox_offline_graph import FORMAL, records


def episode(row, rep, arm):
    if arm == "full":
        slot = BASE / "full" / str(row["candidate_index"]) / "full" / str(rep)
    else:
        slot = BASE / arm / "graph" / str(row["index"]) / "broker" / str(rep)
    v, r = read(slot / "verified.json"), read(slot / "result.json")
    assert v["result_digest"] == digest(r)
    assert (r["task_id"], r["initial_sha256"], r["repeat"], r["model"]) == (
        row["task_id"], row["initial_sha256"], rep, MODEL)
    raw = ROOT / r["raw_directory"]
    costs = charges([v])
    costs["agent_tokens"] = costs["agent_input_tokens"] + costs["agent_output_tokens"]
    costs["simulated_user_tokens"] = sum(v["usage"].get("user", {}).get(k, 0) for k in ("input_tokens","output_tokens"))
    for folder, label in (("judge","judge"), ("backup","selector")):
        events = records(raw / folder / "model_calls.jsonl")
        assert all(e["request"]["model"] == e["response"]["model"] == MODEL for e in events)
        costs[label + "_calls"] = len(events)
        costs[label + "_tokens"] = sum(e["response"]["usage"]["total_tokens"] for e in events)
    costs["total_tokens"] = sum(costs[k] for k in ("agent_tokens", "judge_tokens", "selector_tokens"))
    prefix = records(ROOT / r["prefix_directory"] / "model_calls.jsonl") if arm != "full" else []
    costs["replayed_prefix_tokens"] = sum(e["response"]["usage"]["total_tokens"] for e in prefix)
    costs["live_episode_tokens_including_user"] = (
        costs["total_tokens"] + costs["simulated_user_tokens"] - costs["replayed_prefix_tokens"])
    routes = records(raw / "routes.jsonl")
    deliveries = {d["call_id"]: d for d in records(raw / "broker-disclosure.jsonl") if not d["recovery"]}
    for reason, label in (("match","direct"), ("semantic_match","semantic")):
        hits = [e for e in routes if e["reason"] == reason]
        costs[label + "_hits"] = len(hits)
        costs[label + "_nonempty_deliveries"] = sum(bool(deliveries[e["call_id"]]["fields"]) for e in hits)
    assert costs["direct_hits"] + costs["semantic_hits"] + costs["selector_calls"] == len(routes)
    costs["tool_responses"] = v["disclosure"].get("tool_responses", 0)
    return dict(task=row["task_id"], stratum=row["stratum"], distractions=row.get("distractions",0),
                base=row.get("base_task",row["task_id"]), rep=rep, score=v["score"], costs=costs)


def aggregate(rows, *, stop_on_success=False):
    total = Counter()
    successes = set()
    for r in rows:
        if stop_on_success and r["task"] in successes:
            continue
        total.update(r["costs"])
        total["episodes"] += 1
        if r["score"] == 1:
            successes.add(r["task"])
            total["perfect_episodes"] += 1
    return dict(total, tasks=len({r["task"] for r in rows}), passed_tasks=len(successes))


def summary_for(rows, controls):
    paired = {r["task"] for r in rows if r["score"] == 1}
    output = {}
    for name, stop in (("all_three", False), ("to_first_perfect", True)):
        measure = aggregate(rows, stop_on_success=stop)
        old, new = [aggregate([r for r in group if r["task"] in paired], stop_on_success=stop)
                    for group in (controls, rows)]
        a, b = old.get("sensitive_exact", 0), new.get("sensitive_exact", 0)
        output[name] = dict(measure, paired_tasks=len(paired), paired_baseline_sensitive=a,
                            paired_method_sensitive=b, paired_reduction=(1-b/a) if a else None)
    output["first_encounters"] = aggregate([r for r in rows if r["rep"] == 1])
    return output


def summarize():
    tasks = read(BASE / "lookup/manifest.json")["tasks"]
    training = {row["task_id"] for row in read(FORMAL / "manifest.json")["tasks"] if row["benchmark"] == "ToolSandbox"}
    training_families = {family(name) for name in training}
    for row in tasks:
        base = row.get("base_task", row["task_id"])
        row["stratum"] = ("same_training_base" if base in training else
                          "rewrite" if family(base) in training_families else "new_goal")
    methods = ("full", *ARMS)
    data = {arm: [episode(row, rep, arm) for row in tasks for rep in REPEATS] for arm in methods}
    assert all(any(r["score"] == 1 for r in data["full"] if r["task"] == row["task_id"]) for row in tasks)
    stats = defaultdict(dict)
    for arm in methods:
        for group in ("all", *sorted({r["stratum"] for r in tasks})):
            selected = [r for r in data[arm] if group == "all" or r["stratum"] == group]
            stats[arm][group] = summary_for(selected, data["full"])
        for label, augmented in (("original_menu",False), ("augmented_menu",True)):
            stats[arm][label] = summary_for([r for r in data[arm] if bool(r["distractions"])==augmented], data["full"])
    families = {r["family"] for r in tasks}
    originals = {r.get("base_task", r["task_id"]) for r in tasks}
    write(BASE / "results.json", dict(model=MODEL, episodes=data, metrics=stats,
          business_families=sorted(families), base_task_ids=sorted(originals)))
    lines = ["# ToolSandbox 正式评测", "", f"模型为 {MODEL}。每题三次中至少一次获得官方满分即为成功。",
             f"共 {len(tasks)} 个官方场景，涉及 {len(originals)} 个基础场景、{len(families)} 个按任务名称归类的业务族。",
             "总 token 为主 Agent、相似度判断和选字段之和，包含配对重放的公共前缀。模拟用户用量在逐轮结果另列。",
             "", "| 方法 | 成功任务 | 满分回合 | 交付字段 | 敏感原值 | 配对成功题敏感原值减少 | 直接命中 | 语义命中 | 选字段调用 | 总 token |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    labels = ("完整回复", "LLM 选字段", "图谱＋选字段兜底", "图谱＋相似度判断＋选字段兜底")
    for arm, label in zip(methods, labels):
        s = stats[arm]["all"]["all_three"]
        reduction = "分母为零" if s["paired_reduction"] is None else f'{s["paired_reduction"]:.1%}'
        lines.append(f'| {label} | {s["passed_tasks"]}/{s["tasks"]} | {s.get("perfect_episodes",0)}/{s["episodes"]} | '
                     f'{s["delivered"]} | {s["sensitive_exact"]} | {reduction} | {s["direct_hits"]} | {s["semantic_hits"]} | '
                     f'{s["selector_calls"]} | {s["total_tokens"]:,} |')
    lines.extend(["", "逐题连续得分、两类任务的结果、首次遇到任务及重试到首次成功的统计保存在 [results.json](results.json)。"])
    (BASE / "report.md").write_text("\n".join(lines)+"\n", encoding="utf8")
