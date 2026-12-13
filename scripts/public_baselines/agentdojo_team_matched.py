"""Evaluate separate AgentDojo reader, coordinator and executor contexts."""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agentdojo_graph_rerun as graph
import agentdojo_matched_controls as controls
import broker_prefix
import common
import compare_run
import formal_audit
import toolsandbox_transfer as transfer
from common import ROOT, digest, read, write
from toolsandbox_formal_graph import bind, retry_transport
from toolsandbox_offline_graph import records
from toolsandbox_two_agent import handoff_completion


OUT = controls.OUT.with_name("agentdojo-team-matched-gpt-6-sol-01")
RAW = controls.RAW.with_name(OUT.name)
REPEATS = (1, 2, 3)


def prepare():
    tasks = controls.prepare()
    for size in (2, 3):
        root = OUT / str(size)
        source = read(controls.OUT / "manifest.json")
        spec = dict(source, roles=["reader", "executor"] if size == 2 else
                    ["reader", "coordinator", "executor"], backup_field_options="function-v3",
                    semantic_judge=False, sandbox_agent=graph.MODEL, direct_field_delivery=False)
        direct = dict(spec, sandbox_agent=None, direct_field_delivery=True)
        for location in (root / "direct", root / "direct" / "graph"):
            bind(location / "manifest.json", direct)
            bind(location / "rules.json", read(controls.OUT / "rules.json"))
    return tasks


def slot(size, index, method, repeat):
    root = OUT / str(size)
    if method == "broker":
        root /= "direct/graph"
    return root / str(index) / method / str(repeat)


def episode(size, index, method, repeat):
    graph.configure_native_model()
    retry_transport()
    api = graph.provider()
    root = OUT / str(size)
    raw = RAW / str(size)
    row = read(root / "manifest.json")["tasks"][index]
    assert row["benchmark"] == "AgentDojo"
    compare_run.client = lambda: api
    compare_run.OUT, compare_run.RAW = root, raw
    common.completion = compare_run.completion = handoff_completion(common.completion, coordinator=size == 3)
    if method == "broker":
        raw /= "direct"
        saved = slot(size, index, "full", repeat) / "result.json"
        run = read(saved)
        assert read(saved.with_name("verified.json"))["result_digest"] == digest(run)
        prefix = []
        boundary = None
        for event in records(ROOT / run["raw_directory"] / "model_calls.jsonl"):
            req = event["request"]
            if any(message["role"] == "tool" for message in req["messages"]):
                boundary = digest([event["role"], req["messages"], req.get("tools")])
                break
            prefix.append(event)
        source = raw / "prefix" / str(index) / str(repeat)
        source.mkdir(parents=True, exist_ok=True)
        checkpoint = dict(task_id=row["task_id"], benchmark=row["benchmark"], repeat=repeat,
                          initial_sha256=row["initial_sha256"], model=graph.MODEL, model_calls=len(prefix),
                          first_tool_input_digest=boundary, terminal_without_tool_input=boundary is None)
        if boundary is None:
            checkpoint["official_success_before_first_delivery"] = run["success"]
        (source / "model_calls.jsonl").write_text("".join(json.dumps(e) + "\n" for e in prefix),
                                                   encoding="utf8")
        bind(source / "checkpoint.json", checkpoint)
        transfer.OUT, transfer.RAW = root / "direct", raw
        transfer.run_broker("graph", row, repeat, api, None, plan_graph=graph.build_graph(row, 1))
    else:
        compare_run.run(index, method, repeat, retry_errors=True)


def verify(size, method):
    formal_audit.OUT = OUT / str(size)
    if method == "broker":
        formal_audit.OUT /= "direct/graph"
    formal_audit.MODEL = graph.MODEL
    formal_audit.METHODS = (method,)
    formal_audit.verify("AgentDojo")


def batch(workers):
    rows = prepare()
    def launch(job):
        size, index, method, repeat = job
        log = RAW / "logs" / f"{size}-{index}-{method}-{repeat}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as stream:
            code = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "episode", str(size), str(index),
                 method, str(repeat)], stdout=stream, stderr=stream).returncode
        print(*job, code, flush=True)
    pending = [(size, row["index"], "full", n) for row in rows for n in REPEATS for size in (2, 3)
               if not (slot(size, row["index"], "full", n) / "verified.json").exists()]
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(launch, pending))
        for size in (2, 3):
            verify(size, "full")
        qualified = []
        for row in rows:
            index = row["index"]
            success = []
            for size in (2, 3):
                files = [slot(size, index, "full", n) / "verified.json" for n in REPEATS]
                success.append(all(f.exists() for f in files) and any(read(f)["success"] for f in files))
            if all(success):
                qualified.append(index)
        write(OUT / "screening.json", dict(common_pass=qualified, attempted_tasks=len(rows)))
        if len(qualified) < 10:
            raise SystemExit("Fewer than ten jointly qualified tasks on the original 20")
        selected = qualified[:10]
        bind(OUT / "cohort.json", dict(indices=selected, criterion="official pass within three in both teams"))
        for method in ("allowlist", "broker"):
            jobs = [(size, index, method, n) for index in selected for n in REPEATS for size in (2, 3)
                    if not (slot(size, index, method, n) / "verified.json").exists()]
            list(pool.map(launch, jobs))
            for size in (2, 3):
                verify(size, method)
            if any(not (slot(s, i, a, n) / "verified.json").exists() for s, i, a, n in jobs):
                raise SystemExit(f"Some {method} slots need verification")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("batch", "episode"))
    parser.add_argument("size", type=int, nargs="?", choices=(2, 3))
    parser.add_argument("index", type=int, nargs="?")
    parser.add_argument("method", nargs="?", choices=("full", "allowlist", "broker"))
    parser.add_argument("repeat", type=int, nargs="?", choices=REPEATS)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.action == "batch":
        batch(args.workers)
    else:
        episode(args.size, args.index, args.method, args.repeat)
