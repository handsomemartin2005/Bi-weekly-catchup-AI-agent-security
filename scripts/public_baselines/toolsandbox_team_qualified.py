"""Compare all three methods on tasks passed by both vanilla team sizes."""

import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import toolsandbox_team_screen as screen
import toolsandbox_team_ten as team
from common import ROOT, digest, read, write
from toolsandbox_offline_graph import records
from workspace_branch import plain_text
import re
from statistics import mean
from toolsandbox_formal_graph import bind

OUT = screen.OUT.with_name("ts-team-qualified-gpt-6-sol-01")
RAW = screen.RAW.with_name(OUT.name)
METHODS = {"full": "full", "allowlist": "allowlist", "graph": "broker"}


def slot(root, size, arm, index, repeat):
    return root / str(size) / arm / str(index) / METHODS[arm] / str(repeat)


def audited(path, row, method, repeat):
    if not (path / "verified.json").exists():
        return False
    result, stamp = (read(path / name) for name in ("result.json", "verified.json"))
    assert (result["task_id"], result["initial_sha256"], result["model"], result["method"],
            result["repeat"], result["status"]) == (
                row["task_id"], row["initial_sha256"], team.MODEL, method, repeat, "evaluated")
    assert stamp["result_digest"] == digest(result)
    assert result["evaluation"]["similarity"] == stamp["score"]
    assert result["success"] == (stamp["score"] == 1)
    return True


def prepare():
    selected = read(screen.OUT / "screening.json")["shared"]
    assert len(set(selected)) == len(selected) == 10
    originals = read(screen.SOURCE / "2/manifest.json")
    original_rows = {row["task_id"]: row for row in originals["tasks"]}
    expanded_rows = {row["task_id"]: row for row in read(screen.OUT / "2/manifest.json")["tasks"]}
    tasks = []
    origins = []
    for index, name in enumerate(selected):
        root, row = ((screen.SOURCE, original_rows[name]) if name in original_rows
                     else (screen.OUT, expanded_rows[name]))
        origins.append((root, row["index"]))
        tasks.append(dict(row, index=index, record_source=root.name, record_source_index=row["index"]))
    bind(OUT / "protocol.json", dict(source=screen.OUT.name, worker_wait_seconds=600,
                                    baseline="At least one perfect vanilla run in each architecture"))
    jobs = []
    for size in screen.SIZES:
        source = read(screen.SOURCE / str(size) / "manifest.json")
        base = OUT / str(size)
        spec = dict(source, tasks=tasks, methods=list(METHODS))
        for group in (base, *(base / arm for arm in METHODS)):
            bind(group / "manifest.json", spec)
            bind(group / "rules.json", read(screen.SOURCE / str(size) / "rules.json"))
        bind(base / "seed-graph.json", read(screen.SOURCE / str(size) / "seed-graph.json"))
        for row, (root, source_index) in zip(tasks, origins):
            full_scores = []
            for arm, method in METHODS.items():
                for repeat in screen.REPEATS:
                    dest = slot(OUT, size, arm, row["index"], repeat)
                    if audited(dest, row, method, repeat):
                        if arm == "full":
                            full_scores.append(read(dest / "verified.json")["score"])
                        continue
                    previous = slot(root, size, arm, source_index, repeat)
                    if audited(previous, row, method, repeat):
                        for name in ("result.json", "verified.json"):
                            bind(dest / name, read(previous / name))
                        if arm == "full":
                            full_scores.append(read(dest / "verified.json")["score"])
                    else:
                        assert arm != "full", previous
                        jobs.append((size, row["index"], repeat, arm))
            assert len(full_scores) == 3 and 1 in full_scores
    return jobs


def launch(job):
    size, index, repeat, arm = job
    log = RAW / "logs" / f"{size}-{index}-{repeat}-{arm}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as stream:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "trial", str(size), str(index), str(repeat), arm],
            stdout=stream, stderr=stream,
        )
    row = read(OUT / str(size) / "manifest.json")["tasks"][index]
    verified = result.returncode == 0 and audited(slot(OUT, size, arm, index, repeat), row, METHODS[arm], repeat)
    print(*job, "verified" if verified else "pending", flush=True)
    return verified


def batch(workers):
    jobs = prepare()
    # Start both methods promptly, with at most two concurrent native Broker workers.
    with ThreadPoolExecutor(min(2, workers)) as broker, ThreadPoolExecutor(workers) as controls:
        futures = [(broker if job[-1] == "graph" else controls).submit(launch, job) for job in jobs]
        for future in as_completed(futures):
            future.result()
    remaining = prepare()
    if remaining:
        raise SystemExit(f"{len(remaining)} slots pending verification")
    summarize()


def disclosures(raw, size, arm, stamp):
    boundary_log = "broker-disclosure.jsonl" if arm == "graph" else "disclosure.jsonl"
    deliveries = {item["call_id"]: item["fields"] for item in records(raw / boundary_log)}
    handoffs = records(raw / "handoffs.jsonl")
    reader_calls = records(raw / "reader/model_calls.jsonl")
    coordinator_calls = records(raw / "coordinator/model_calls.jsonl")
    executor_inputs = {}
    for event in records(raw / "executor/model_calls.jsonl"):
        for message in event["request"]["messages"]:
            if message["role"] == "tool":
                uid, content = message["tool_call_id"], plain_text(message["content"])
                assert executor_inputs.setdefault(uid, content) == content
    assert set(executor_inputs) == set(deliveries) == {entry["uid"] for entry in handoffs}
    assert len(reader_calls) == len(handoffs)
    assert len(coordinator_calls) == (len(handoffs) if size == 3 else 0)
    counts = dict(reader=0, coordinator=0, executor=0)
    import json
    for index, handoff in enumerate(handoffs):
        uid, note = handoff["uid"], handoff["note"]
        reader = reader_calls[index]
        assert json.loads(reader["request"]["messages"][-1]["content"])["reply"] == handoff["view"]
        assert (reader["response"]["choices"][0]["message"]["content"] or "") == note
        if size == 3:
            coordinator = coordinator_calls[index]
            assert json.loads(coordinator["request"]["messages"][-1]["content"])["findings"] == note
            assert (coordinator["response"]["choices"][0]["message"]["content"] or "") == handoff["instruction"]
            assert executor_inputs[uid] == "Coordinator handoff: " + handoff["instruction"]
        else:
            assert executor_inputs[uid] == "Reader handoff: " + note
        for field in deliveries[uid]:
            if field["sensitive"] and field["kind"] == "exact":
                pattern = r"(?<!\w)" + re.escape(str(field["delivered"])) + r"(?!\w)"
                counts["reader"] += 1
                counts["coordinator"] += size == 3 and bool(re.search(pattern, note))
                counts["executor"] += bool(re.search(pattern, executor_inputs[uid]))
    assert counts["reader"] == stamp["disclosure"].get("sensitive_exact", 0)
    return counts


def summarize():
    assert not prepare(), "Some planned rounds still require verification"
    summary = {}
    for size in screen.SIZES:
        tasks = read(OUT / str(size) / "manifest.json")["tasks"]
        rows = {}
        for arm in METHODS:
            episodes = {}
            for row in tasks:
                for repeat in screen.REPEATS:
                    path = slot(OUT, size, arm, row["index"], repeat)
                    result, stamp = (read(path / name) for name in ("result.json", "verified.json"))
                    raw = ROOT / result["raw_directory"]
                    episodes[row["task_id"], repeat] = dict(
                        score=stamp["score"], sensitive=disclosures(raw, size, arm, stamp))
            rows[arm] = episodes
        def totals(episodes, keys):
            return {role: sum(episodes[key]["sensitive"][role] for key in keys)
                    for role in ("reader", "coordinator", "executor")}
        passed = {arm: {key for key, value in entries.items() if value["score"] == 1}
                  for arm, entries in rows.items()}
        arms = {arm: dict(rounds=len(entries), perfect_rounds=len(passed[arm]),
                          passed_tasks=len({task for task, _ in passed[arm]}),
                          mean_similarity=mean(value["score"] for value in entries.values()),
                          sensitive=totals(entries, entries))
                for arm, entries in rows.items()}
        comparisons = {}
        for baseline in ("full", "allowlist"):
            both = sorted(passed[baseline] & passed["graph"])
            comparisons[baseline] = dict(
                matched_rounds=both, baseline=totals(rows[baseline], both), graph=totals(rows["graph"], both))
        summary[str(size)] = dict(arms=arms, broker_comparisons=comparisons)
    write(OUT / "summary.json", summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    commands.add_parser("report")
    run = commands.add_parser("batch")
    run.add_argument("--workers", type=int, default=3)
    trial = commands.add_parser("trial")
    trial.add_argument("size", type=int, choices=screen.SIZES)
    trial.add_argument("index", type=int)
    trial.add_argument("repeat", type=int, choices=screen.REPEATS)
    trial.add_argument("arm", choices=("allowlist", "graph"))
    args = parser.parse_args()
    if args.action == "trial":
        team.OUT, team.RAW = OUT, RAW
        team.WORKER_WAIT_SECONDS = read(OUT / "protocol.json")["worker_wait_seconds"]
        team.trial(args.size, args.index, args.repeat, args.arm)
    elif args.action == "batch":
        batch(args.workers)
    elif args.action == "report":
        summarize()
    else:
        jobs = prepare()
        for size in screen.SIZES:
            for arm in METHODS:
                print(size, arm, 30 - sum(s == size and a == arm for s, _, _, a in jobs), 30)
