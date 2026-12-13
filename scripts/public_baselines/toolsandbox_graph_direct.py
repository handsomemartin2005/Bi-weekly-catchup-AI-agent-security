"""Run graph field routing from frozen ToolSandbox initial states."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
import sys
from uuid import uuid4

import common
from common import ROOT, digest, read, write
from b7_accounting import scalars
from field_plan_router import project_fields, propose_fields
from formal_audit import charges
from public_controls import decode
import toolsandbox_offline_graph as offline


FORMAL = ROOT / "benchmarks/results/public-formal-60"
OUT = FORMAL.parent / "toolsandbox-graph-gpt-6-sol-direct-01"
RAW = FORMAL.parent / "private" / OUT.name
SEED = FORMAL.parent / "ts-offline-graph-01/graph.json"
MODEL = "gpt-6-sol"
ROUNDS = (1, 2, 3)


def tasks():
    return [row for row in read(FORMAL / "manifest.json")["tasks"] if row["benchmark"] == "ToolSandbox"]


def prepare():
    manifest = read(FORMAL / "manifest.json")
    assert len(tasks()) == 20
    write(OUT / "manifest.json", dict(
        manifest, model=MODEL, simulated_user_model=MODEL, field_selection_model=MODEL,
        similarity_model=MODEL, methods={"broker": "Graph + LLM, direct delivery"},
        source_digest=digest(manifest), seed_digest=digest(read(SEED)),
        plan_protocol="historical verified seed excludes target task; verified earlier rounds may update graph",
        business_clock="first provider timestamp of each historical full-response run",
        sandbox_agent=None, direct_field_delivery=True))
    write(OUT / "rules.json", read(FORMAL / "rules.json"))


def slot(index, repeat):
    return OUT / str(index) / "broker" / str(repeat) / "result.json"


def graph_for(target, repeat):
    seed = read(SEED)
    assert read(OUT / "manifest.json")["seed_digest"] == digest(seed)
    policies = []
    for policy in seed["policies"]:
        if all(kind == "exact" for _, kind in policy["fields"]):
            sources = [source for source in policy["sources"] if source[0] != target["task_id"]]
            if sources:
                policies.append(dict(policy, sources=sources))
    learned = offline.PlanGraph()
    for row in tasks():
        for n in range(1, repeat):
            path = slot(row["index"], n)
            if path.exists() and path.with_name("verified.json").exists() and read(path)["success"]:
                learned.learn([offline.episode(row, n, source=OUT)])
    return offline.PlanGraph.from_snapshot(policies + learned.dump())


def append(folder, filename, record):
    with (folder / filename).open("a", encoding="utf8") as stream:
        print(json.dumps(record, ensure_ascii=False), file=stream)


class DirectEpisode:
    def __init__(self, graph, judge_plan=None, before_call=None):
        self.graph = graph
        self.judge_plan = judge_plan
        self.before_call = before_call
        self.frames = {}

    def __call__(self, api, folder, role, messages, tools):
        if str(role).lower() != "agent":
            return common.completion(api, folder, role, messages, tools)
        schemas = {t["function"]["name"]: t["function"] for t in tools or []}
        actions = {call["id"]: call["function"] for m in messages for call in m.get("tool_calls") or []}
        instruction = " ".join(m["content"] for m in messages if m["role"] == "user")
        outgoing, previous = [], ""
        for message in messages:
            if message["role"] != "tool":
                outgoing.append(message)
                continue
            uid = message["tool_call_id"]
            action = actions[uid]
            tool = action["name"]
            if uid not in self.frames:
                raw = decode(message["content"], "ToolSandbox")
                options = {path: tuple("*" if isinstance(part, int) else part for part in path)
                           for path, _ in scalars(raw, include_empty=True)}
                allowed, route = propose_fields(
                    self.graph, instruction, tool, raw, schemas[tool], json.loads(action["arguments"]),
                    previous, sorted(set(options.values())), api, folder, common.completion,
                    semantic_judge=True, option_format="function-v3", judge_plan=self.judge_plan)
                selected = {path: value for path, value in scalars(raw, include_empty=True)
                            if options[path] in allowed}
                frame = dict(payload=project_fields(raw, selected), catalog=[],
                             fields=[dict(kind="EXACT", value=value) for value in selected.values()])
                self.frames[uid] = frame
                append(folder, "routes.jsonl", dict(call_id=uid, **route))
                append(folder, "decisions.jsonl", dict(call_id=uid, tool=tool, raw=raw, frame=frame, denial=None))
            frame = self.frames[uid]
            content = json.dumps({key: frame[key] for key in ("payload", "catalog")}, ensure_ascii=False)
            outgoing.append(dict(message, content=content))
            previous = tool
        if self.before_call is not None:
            outgoing, tools = self.before_call(api, folder, outgoing, tools)
        return common.completion(api, folder, role, outgoing, tools)


def episode(index, repeat, *, graph=None, judge_plan=None, clock=None, before_call=None):
    import b7_accounting
    import compare_run
    import compare_summary
    from openai import OpenAI
    from toolsandbox_clock import install

    row = next(row for row in tasks() if row["index"] == index)
    path = slot(index, repeat)
    if clock is None:
        historic = read(FORMAL / str(index) / "full" / str(repeat) / "result.json")
        clock = offline.records(ROOT / historic["raw_directory"] / "model_calls.jsonl")[0]["response"]["created"]
    install(clock)
    common.MODEL = MODEL
    compare_summary.OUT = b7_accounting.OUT = OUT
    if not path.exists():
        folder = RAW / str(index) / str(repeat) / uuid4().hex[:8]
        folder.mkdir(parents=True)
        endpoint = read(FORMAL.parent / "common-nine-comparison-01" / MODEL / "manifest.json")["url"]
        api = OpenAI(api_key=os.environ["GPT_API"].strip(), base_url=endpoint, timeout=100, max_retries=3)
        if graph is None:
            graph = graph_for(row, repeat)
        success, evaluation = compare_run.run_ts(row, folder, api, DirectEpisode(graph, judge_plan, before_call))
        prefix = folder / "prefix"
        prefix.mkdir()
        write(prefix / "checkpoint.json", {"first_tool_input_digest": None})
        write(path, dict(task_id=row["task_id"], benchmark="ToolSandbox", initial_sha256=row["initial_sha256"],
                         model=MODEL, simulated_user_model=MODEL, repeat=repeat, method="broker", status="evaluated",
                         success=success, evaluation=evaluation, raw_directory=folder.relative_to(ROOT).as_posix(),
                         prefix_directory=prefix.relative_to(ROOT).as_posix(), recovery_requests=0,
                         trials={"EXPLORATION": 0, "CONFIRMATION": 0}))
    record = read(path)
    if compare_summary.recheck(row, record) != record["success"]:
        raise ValueError(f"Official score mismatch for {index}/{repeat}")
    counts = b7_accounting.inspect(record, index=index)
    write(path.with_name("verified.json"), dict(result_digest=digest(record), success=record["success"], **counts))


def report():
    per_task, routes = [], Counter()
    for row in tasks():
        runs = []
        for repeat in ROUNDS:
            path = slot(row["index"], repeat)
            stamp = path.with_name("verified.json")
            if not stamp.exists():
                continue
            checked, record = read(stamp), read(path)
            assert checked["result_digest"] == digest(record)
            runs.append(dict(checked, repeat=repeat))
            folder = ROOT / record["raw_directory"]
            for route in offline.records(folder / "routes.jsonl"):
                routes[route["reason"]] += 1
                routes["invalid_field_selection"] += route["invalid_backup"]
            for role in ("backup", "judge"):
                routes[role + "_calls"] += sum(1 for _ in offline.records(folder / role / "model_calls.jsonl"))
        stop = next((i for i, run in enumerate(runs, 1) if run["success"]), len(runs))
        per_task.append(dict(task_id=row["task_id"], runs=runs,
                             until_first_success=charges(runs[:stop]) if len(runs) == len(ROUNDS) else None))
    totals = Counter()
    for entry in per_task:
        if entry["until_first_success"] is not None:
            totals.update(entry["until_first_success"])
    write(OUT / "results.json", dict(
        verified=sum(len(t["runs"]) for t in per_task), allocated=len(tasks()) * len(ROUNDS),
        successful_rounds=sum(r["success"] for t in per_task for r in t["runs"]),
        successful_tasks=sum(any(r["success"] for r in t["runs"]) for t in per_task),
        complete_tasks=sum(t["until_first_success"] is not None for t in per_task),
        until_first_success=totals, routes=routes, tasks=per_task))


def launch(index, repeat):
    if slot(index, repeat).with_name("verified.json").exists():
        return True
    log = RAW / "logs" / f"{index}-{repeat}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as stream:
        status = subprocess.run([sys.executable, "-X", "utf8", __file__, "episode", str(index), str(repeat)],
                                cwd=ROOT, stdout=stream, stderr=stream).returncode
    print(index, repeat, status, flush=True)
    return status == 0


def batch(workers):
    prepare()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for repeat in ROUNDS:
            results = list(pool.map(lambda row: launch(row["index"], repeat), tasks()))
            report()
            if not all(results):
                return 1
    return 0


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "prepare":
        prepare()
    elif action == "episode":
        episode(*map(int, sys.argv[2:]))
    elif action == "batch":
        sys.exit(batch(int(sys.argv[2])))
    elif action == "report":
        report()
