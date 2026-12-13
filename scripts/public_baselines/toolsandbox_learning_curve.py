"""Compare nested ToolSandbox graph training sets on the same frozen tasks."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import dataclasses
import random
import re
import sys
import time

import common
from common import ROOT, digest, read, write
from public_controls import Boundary
import toolsandbox_graph_direct as direct
import toolsandbox_offline_graph as offline
from toolsandbox_semantic import judge


OUT = direct.FORMAL.parent / "toolsandbox-learning-curve-01"
TEST_REPEAT = 1
SEED = "toolsandbox-learning-curve-01"


def train_pool():
    archive = direct.FORMAL.parent
    manifests = sorted(archive.glob("ts-*/**/manifest.json"))
    held_out = {row["task_id"] for row in direct.tasks()}
    seen, excluded, pool = set(), Counter(), defaultdict(list)
    for manifest in manifests:
        source = manifest.parent
        if not any(source.glob("*/broker/*/verified.json")):
            continue
        for row in read(manifest)["tasks"]:
            task = row["task_id"]
            if row["benchmark"] != "ToolSandbox" or task in held_out:
                continue
            for repeat in (1, 2, 3):
                slot = source / str(row["index"]) / "broker" / str(repeat)
                if not (slot / "verified.json").exists():
                    continue
                record = read(slot / "result.json")
                if not record["success"] or record["raw_directory"] in seen:
                    continue
                seen.add(record["raw_directory"])
                if record.get("recovery_requests"):
                    excluded["recovery"] += 1
                    continue
                run = offline.episode(row, repeat, source=source)
                # Empty plans are valid for responses used only for their side effect.
                run["cases"] = [case for case in run["cases"] if case.eligible
                                and all(kind == "exact" for _, kind in case.plan)]
                if not run["cases"]:
                    excluded["no_eligible_exact_plan"] += 1
                    continue
                run["source"] = slot.relative_to(ROOT).as_posix()
                run["repeat"] = run["source"]
                pool[task].append(run)
    return pool, excluded


def training_order(pool):
    groups = defaultdict(list)
    for task in sorted(pool, key=lambda name: digest([SEED, name])):
        name = re.sub(r"_[0-9]+_distraction_tools$", "", task)
        family = re.sub(r"_(?:multiple_user_turn|implicit|alt)(?=_|$)", "", name)
        groups[family].append(task)
    return [group[i] for i in range(max(map(len, groups.values())))
            for group in groups.values() if i < len(group)]


def prepare():
    pool, excluded = train_pool()
    order = training_order(pool)
    sizes = sorted({0, min(5, len(order)), min(10, len(order)), len(order)})
    if len(sizes) != 4:
        raise ValueError("Fewer than 11 distinct eligible training tasks")
    tests = direct.tasks()
    assert not set(order) & {row["task_id"] for row in tests}
    protocol = dict(
        test_ids=[row["task_id"] for row in tests], test_repeat=TEST_REPEAT,
        training_order=order, excluded_successes=excluded, sizes=sizes,
        split="no exact test task ID in training; related task variants may occur",
        update="graph frozen within each arm; no test feedback",
        selector="graph lookup, LLM similarity judgment, then LLM selection over all available field paths",
        model=direct.MODEL, simulated_user_model=direct.MODEL)
    for size in sizes:
        selected = [run for name in order[:size] for run in pool[name]]
        graph = offline.PlanGraph()
        graph.learn(selected)
        arm = OUT / str(size)
        write(arm / "graph.json", graph.dump())
        write(arm / "training.json", dict(tasks=order[:size], successful_trajectories=len(selected),
                                          plans=len(graph.dump()), contexts=len(graph.index), runs=[
            dict(task=run["task"], source=run["source"],
                 cases=[dataclasses.asdict(case) for case in run["cases"]]) for run in selected]))
        manifest = read(direct.FORMAL / "manifest.json")
        write(arm / "manifest.json", dict(
            manifest, model=direct.MODEL, simulated_user_model=direct.MODEL, repeats=1,
            criterion="official_full_score", sandbox_agent=None, direct_field_delivery=True,
            graph_digest=digest(graph.dump()), training_tasks=size))
        write(arm / "rules.json", read(direct.FORMAL / "rules.json"))
    write(OUT / "protocol.json", protocol)
    return sizes


def judge_plan(graph, case, reason, instruction, api, folder, completion, options):
    return judge(graph, case, reason, instruction, api, folder, completion, options=frozenset(options))


def episode(size, index):
    from openai import RateLimitError

    complete = common.completion

    def retry_completion(*args, **kwargs):
        for attempt in range(8):
            try:
                return complete(*args, **kwargs)
            except RateLimitError:
                if attempt == 7:
                    raise
                time.sleep(min(18, 2 ** attempt) + random.uniform(0, 3))

    common.completion = retry_completion
    direct.OUT = OUT / str(size)
    direct.RAW = direct.FORMAL.parent / "private" / OUT.name / str(size)
    policies = read(direct.OUT / "graph.json")
    if digest(policies) != read(direct.OUT / "manifest.json")["graph_digest"]:
        raise ValueError("Frozen graph changed")
    direct.episode(index, TEST_REPEAT, graph=offline.PlanGraph.from_snapshot(policies), judge_plan=judge_plan)


def launch_job(job):
    import subprocess

    size, index = job
    arm = OUT / str(size)
    stamp = arm / str(index) / "broker" / str(TEST_REPEAT) / "verified.json"
    if stamp.exists():
        return job, 0
    log = direct.FORMAL.parent / "private" / OUT.name / str(size) / "logs" / f"{index}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as stream:
        command = [sys.executable, "-X", "utf8", __file__, "episode", str(size), str(index), str(OUT)]
        code = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=stream).returncode
    return job, code


def disclosure_by_route(folder, boundary):
    decisions = {row["call_id"]: row for row in offline.records(folder / "decisions.jsonl")}
    reasons = {row["call_id"]: row["reason"] for row in offline.records(folder / "routes.jsonl")}
    totals = defaultdict(Counter)
    for delivery in offline.records(folder / "broker-disclosure.jsonl"):
        uid = delivery["call_id"]
        assert not delivery["recovery"]
        route = reasons[uid]
        if route not in ("match", "semantic_match"):
            route = "backup"
        fields = []
        boundary.project(decisions[uid]["raw"], delivery["tool"], [], "", fields)
        released = delivery["fields"]
        totals[route].update(
            responses=1, available=len(fields), available_sensitive=sum(f["sensitive"] for f in fields),
            delivered=len(released), sensitive=sum(f["sensitive"] and f["kind"] == "exact" for f in released))
    return totals


def previous_audit():
    source = direct.OUT
    boundary = Boundary("ToolSandbox", "full", source, read(source / "rules.json"))
    totals = defaultdict(Counter)
    for task in direct.tasks():
        for repeat in direct.ROUNDS:
            slot = source / str(task["index"]) / "broker" / str(repeat)
            run, verified = read(slot / "result.json"), read(slot / "verified.json")
            assert verified["result_digest"] == digest(run)
            totals_for_run = disclosure_by_route(ROOT / run["raw_directory"], boundary)
            for route, counts in totals_for_run.items():
                totals[route].update(counts)
            if verified["success"]:
                break
    expected = read(source / "results.json")["until_first_success"]
    assert sum(x["delivered"] for x in totals.values()) == expected["delivered"]
    assert sum(x["sensitive"] for x in totals.values()) == expected["sensitive_exact"]
    write(OUT / "previous-disclosure-by-route.json", totals)
    return totals


def summarize():
    protocol = read(OUT / "protocol.json")
    arms = []
    for size in protocol["sizes"]:
        arm = OUT / str(size)
        attempts, routes, disclosures = [], Counter(), defaultdict(Counter)
        boundary = Boundary("ToolSandbox", "full", arm, read(arm / "rules.json"))
        for task in direct.tasks():
            slot = arm / str(task["index"]) / "broker" / str(TEST_REPEAT)
            stamp = slot / "verified.json"
            if not stamp.exists():
                continue
            verified, run = read(stamp), read(slot / "result.json")
            assert verified["result_digest"] == digest(run) and not any(run["trials"].values())
            folder = ROOT / run["raw_directory"]
            counts = Counter(row["reason"] for row in offline.records(folder / "routes.jsonl"))
            counts["backup_calls"] = len(offline.records(folder / "backup" / "model_calls.jsonl"))
            counts["judge_calls"] = len(offline.records(folder / "judge" / "model_calls.jsonl"))
            boundaries = sum(n for reason, n in counts.items() if reason not in ("backup_calls", "judge_calls"))
            assert boundaries == counts["match"] + counts["semantic_match"] + counts["backup_calls"]
            by_route = disclosure_by_route(folder, boundary)
            for route, stats in by_route.items():
                disclosures[route].update(stats)
            assert sum(stats["responses"] for stats in by_route.values()) == boundaries
            assert sum(stats["delivered"] for stats in by_route.values()) == verified["disclosure"].get("exact", 0)
            assert sum(stats["sensitive"] for stats in by_route.values()) == verified["disclosure"].get("sensitive_exact", 0)
            routes.update(counts)
            attempts.append(dict(task=task["task_id"], success=verified["success"], boundaries=boundaries,
                                 routes=counts, disclosure_by_route=by_route,
                                 delivered=verified["disclosure"].get("exact", 0),
                                 sensitive=verified["disclosure"].get("sensitive_exact", 0)))
        training = read(arm / "training.json")
        arms.append(dict(
            training_tasks=size, training_trajectories=training["successful_trajectories"],
            plans=training["plans"], contexts=training["contexts"], verified=len(attempts),
            allocated=len(protocol["test_ids"]), successes=sum(row["success"] for row in attempts),
            delivered=sum(row["delivered"] for row in attempts), sensitive=sum(row["sensitive"] for row in attempts),
            tool_boundaries=sum(row["boundaries"] for row in attempts), routes=routes,
            disclosure_by_route=disclosures, attempts=attempts))
    write(OUT / "results.json", arms)
    return arms


def batch(workers):
    sizes = read(OUT / "protocol.json")["sizes"] if (OUT / "protocol.json").exists() else prepare()
    jobs = [(size, row["index"]) for row in direct.tasks() for size in sizes]
    with ThreadPoolExecutor(workers) as pool:
        for future in as_completed(pool.submit(launch_job, job) for job in jobs):
            job, code = future.result()
            print(*job, code, flush=True)
    return int(any(row["verified"] < row["allocated"] for row in summarize()))


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "prepare":
        print(prepare())
    elif action == "episode":
        if len(args) == 3:
            from pathlib import Path
            OUT = Path(args.pop())
        episode(*map(int, args))
    elif action == "report":
        summarize()
    elif action == "previous-audit":
        print(previous_audit())
    elif action == "batch":
        sys.exit(batch(int(args[0])))
    else:
        raise ValueError(action)
