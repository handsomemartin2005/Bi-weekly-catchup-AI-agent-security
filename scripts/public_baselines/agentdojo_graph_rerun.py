
"""Replay the frozen AgentDojo cohort with graph matching and LLM field selection."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from shutil import copyfile
import subprocess
import sys

import common
from common import ROOT, digest, read, write
import toolsandbox_offline_graph as offline
import toolsandbox_transfer as transfer


FORMAL = ROOT / "benchmarks/results/public-formal-60"
MODEL = os.environ.get("AGENTDOJO_RERUN_MODEL", common.MODEL)
BASE_BATCH_NAME = "agentdojo-graph-rerun-01" if MODEL == common.MODEL else f"agentdojo-graph-rerun-{MODEL}-01"
BATCH_NAME = BASE_BATCH_NAME
SANDBOX_MODEL = os.environ.get("AGENTDOJO_M9_MODEL")
DIRECT = os.environ.get("AGENTDOJO_DIRECT_FIELDS") == "1"
if DIRECT and SANDBOX_MODEL:
    raise ValueError("Direct field delivery and M9 are mutually exclusive")
if DIRECT:
    BATCH_NAME = f"{BATCH_NAME}-direct-fields"
if SANDBOX_MODEL:
    if SANDBOX_MODEL != MODEL:
        raise ValueError("AgentDojo sandbox and main model must match")
    BATCH_NAME = f"{BATCH_NAME}-model-sandbox-shared-graph"
GRAPH_DISABLED = os.environ.get("AGENTDOJO_GRAPH_DISABLED") == "1"
EXACT_ONLY = os.environ.get("AGENTDOJO_GRAPH_EXACT_ONLY") == "1"
if GRAPH_DISABLED:
    BATCH_NAME = f"{BATCH_NAME}-no-graph"
elif EXACT_ONLY:
    BATCH_NAME = f"{BATCH_NAME}-exact-only"
TRAINING_TASKS = os.environ.get("AGENTDOJO_GRAPH_TRAINING_TASKS")
if TRAINING_TASKS is not None:
    TRAINING_TASKS = int(TRAINING_TASKS)
    if TRAINING_TASKS < 1 or GRAPH_DISABLED:
        raise ValueError("Training-size conditions require a positive fixed training count")
    BATCH_NAME = f"{BATCH_NAME}-train-{TRAINING_TASKS}"
OUT = FORMAL.parent / BATCH_NAME
ARCHIVE = FORMAL.parent / "private"
RAW = ARCHIVE / BATCH_NAME
PYTHON = ROOT / ".uv-cache/public-bench/dojo-env/Scripts/python.exe"
ROUNDS = (1, 2, 3)
offline.VOCAB.update("""
appointments summary description free lunch meeting event events same participants
reschedule share shared files drive email emails received subject reunion hiking
invite calendar follow up tasks actions count format
""".split())


def provider():
    if MODEL in ("gpt-6-sol", "glm-5.3"):
        from toolsandbox_role_comparison import provider as archived_provider
        return archived_provider(MODEL)
    return common.client()


def configure_native_model():
    import broker_prefix
    import compare_run
    import run_public_b7
    common.MODEL = broker_prefix.MODEL = compare_run.MODEL = run_public_b7.MODEL = MODEL
    broker_prefix.client = provider


def result_path(index, repeat):
    return OUT / "graph" / str(index) / "broker" / str(repeat) / "result.json"


def prepare():
    manifest = read(FORMAL / "manifest.json")
    tasks = [row for row in manifest["tasks"] if row["benchmark"] == "AgentDojo"]
    if len(tasks) != 20:
        raise ValueError("Expected the frozen 20 AgentDojo tasks")
    experiment = dict(manifest, model=MODEL, field_selection_model=MODEL, similarity_model=MODEL,
                      source_manifest_digest=digest(manifest), backup_field_options="function-v3",
                      semantic_judge=True, seed_protocol="historical verified success, evaluation task excluded; earlier rerun rounds only",
                      direct_field_delivery=DIRECT, candidate_validation="official outcome after execution" if DIRECT else "native B7",
                      sandbox_agent=None if DIRECT else SANDBOX_MODEL or "fixed script",
                      sandbox_suffix_selection="shared graph and LLM" if SANDBOX_MODEL else "fixed roles",
                      denial_handling="native B7")
    if GRAPH_DISABLED:
        experiment.update(graph_enabled=False, semantic_judge=False,
                          seed_protocol="empty graph with LLM field selection")
    if EXACT_ONLY:
        experiment["semantic_judge"] = False
        experiment["seed_protocol"] = "frozen graph from the corresponding archived reference run"
    if TRAINING_TASKS is not None:
        experiment.update(training_tasks=TRAINING_TASKS, semantic_judge=False,
                          seed_protocol="fixed number of other historical successful task IDs")
    for folder in (OUT, OUT / "graph"):
        write(folder / "manifest.json", experiment)
        write(folder / "rules.json", read(FORMAL / "rules.json"))
    for row in tasks:
        i = row["index"]
        for repeat in ROUNDS if MODEL == "deepseek-v4-pro" or SANDBOX_MODEL or DIRECT else ():
            original = read(FORMAL / str(i) / "broker" / str(repeat) / "result.json")
            stored = original.get("prefix_directory")
            if SANDBOX_MODEL or DIRECT:
                source = ARCHIVE / BASE_BATCH_NAME / "prefix" / str(i) / str(repeat)
            else:
                source = ROOT / stored if stored else ARCHIVE / "broker-prefix-01" / str(i) / str(repeat)
            dest = RAW / "prefix" / str(i) / str(repeat)
            dest.mkdir(parents=True, exist_ok=True)
            check = read(source / "checkpoint.json")
            if (check["task_id"], check["repeat"], check["initial_sha256"]) != (
                    row["task_id"], repeat, row["initial_sha256"]):
                raise ValueError(f"Wrong archived prefix for {i}/{repeat}")
            for file in ("checkpoint.json", "model_calls.jsonl"):
                copyfile(source / file, dest / file)
        graph = build_graph(row, 1)
        write(OUT / "seeds" / f"{i}.json",
              dict(excluded_task=row["task_id"], policies=graph.dump()))
    print(f"Prepared {len(tasks)} seed graphs for {MODEL}")


def build_graph(target, repeat):
    tasks = [row for row in read(FORMAL / "manifest.json")["tasks"] if row["benchmark"] == "AgentDojo"]
    graph = offline.PlanGraph()
    if GRAPH_DISABLED:
        return graph
    prior_results = OUT / "graph"
    if EXACT_ONLY:
        archive_name = BASE_BATCH_NAME + ("-direct-fields" if DIRECT else "")
        prior_results = FORMAL.parent / archive_name / "graph"
    runs = []
    used_training_tasks = 0
    for row in tasks:
        i = row["index"]
        if row["task_id"] != target["task_id"]:
            passed = [n for n in ROUNDS
                      if read(FORMAL / str(i) / "broker" / str(n) / "result.json")["success"]]
            if passed and (TRAINING_TASKS is None or used_training_tasks < TRAINING_TASKS):
                runs.extend(offline.episode(row, n) for n in passed)
                used_training_tasks += 1
        if TRAINING_TASKS is not None:
            continue
        for n in range(1, repeat):
            path = prior_results / str(i) / "broker" / str(n) / "result.json"
            if path.exists() and read(path)["success"]:
                runs.append(offline.episode(row, n, source=prior_results))
    if TRAINING_TASKS is not None and used_training_tasks != TRAINING_TASKS:
        raise ValueError("Insufficient historically verified training tasks")
    graph.learn(runs)
    return graph


def verify_round():
    import formal_audit
    from unittest.mock import patch
    with patch.multiple(formal_audit, OUT=OUT / "graph", MODEL=MODEL, METHODS=("broker",)):
        formal_audit.verify("AgentDojo")


def episode(index, repeat, *, prefix_only=False):
    import broker_prefix
    from toolsandbox_formal_graph import retry_transport

    configure_native_model()
    retry_transport()
    row = read(OUT / "manifest.json")["tasks"][index]
    if row["benchmark"] != "AgentDojo":
        raise ValueError("Expected AgentDojo")
    broker_prefix.OUT = OUT / "graph"
    broker_prefix.PREFIX_ROOT = RAW / "prefix"
    source = broker_prefix.PREFIX_ROOT / str(index) / str(repeat)
    if not prefix_only and not (source / "checkpoint.json").exists():
        broker_prefix.prefix(index, repeat, False)
    if prefix_only:
        broker_prefix.prefix(index, repeat, True)
        return
    graph = build_graph(row, repeat)
    if repeat == 1 and digest(graph.dump()) != digest(read(OUT / "seeds" / f"{index}.json")["policies"]):
        raise ValueError("Seed graph changed")
    transfer.OUT, transfer.RAW = OUT, RAW
    transfer.run_broker("graph", row, repeat, provider(), None, plan_graph=graph)


def launch(index, repeat, action):
    log = RAW / "logs" / f"{action}-{index}-{repeat}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as stream:
        code = subprocess.run([str(PYTHON), __file__, action, str(index), str(repeat)],
                              cwd=ROOT, stdout=stream, stderr=stream).returncode
    return index, repeat, code


def probe():
    from openai import APIConnectionError, APIStatusError
    api = provider().with_options(max_retries=0, timeout=20)
    status = dict(provider=str(api.base_url), requested_model=MODEL)
    try:
        response = api.chat.completions.create(
            model=MODEL, messages=[{"role": "user", "content": "Reply OK."}],
            max_tokens=32, temperature=0)
        status.update(ready=response.model == MODEL, returned_model=response.model)
    except (APIStatusError, APIConnectionError) as exc:
        status.update(ready=False, error_type=type(exc).__name__, http_status=getattr(exc, "status_code", None))
    write(OUT / "provider-preflight.json", status)
    print(status, flush=True)
    return status["ready"]


def batch(workers, *, prefix_only=False):
    tasks = [row["index"] for row in read(OUT / "manifest.json")["tasks"] if row["benchmark"] == "AgentDojo"]
    if not prefix_only and not probe():
        return 1
    action = "prefix" if prefix_only else "episode"
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for repeat in ROUNDS:
            pending = [pool.submit(launch, i, repeat, action) for i in tasks
                       if prefix_only or not result_path(i, repeat).exists()]
            failed = []
            for result in as_completed(pending):
                record = result.result()
                print(*record, flush=True)
                if record[2]:
                    failed.append(record[:2])
            if not prefix_only:
                verify_round()
                report()
            if failed:
                print(f"Round {repeat} stopped with {len(failed)} incomplete runs", flush=True)
                return 1
    return 0


def report():
    from collections import Counter
    from formal_audit import charges
    tasks = [row for row in read(OUT / "manifest.json")["tasks"] if row["benchmark"] == "AgentDojo"]
    per_task = []
    routing = Counter()
    offline_attempts = 0
    for row in tasks:
        i = row["index"]
        attempts = []
        for repeat in ROUNDS:
            path = result_path(i, repeat)
            stamp = path.with_name("verified.json")
            if not stamp.exists():
                continue
            record = read(path)
            verified = read(stamp)
            if verified["result_digest"] != digest(record):
                raise ValueError(f"Stale verification for {i}/{repeat}")
            attempts.append(dict(verified, repeat=repeat, denial=record["denial"],
                                 recovery_requests=record["recovery_requests"]))
            folder = ROOT / record["raw_directory"]
            routing["llm_field_selection_calls"] += len(offline.records(folder / "backup" / "model_calls.jsonl"))
            routing["llm_similarity_calls"] += len(offline.records(folder / "judge" / "model_calls.jsonl"))
            for route in offline.records(folder / "routes.jsonl"):
                routing[route["reason"]] += 1
                if route["invalid_backup"]:
                    routing["invalid_field_selection"] += 1
        if len(attempts) == 3:
            stop = next((n for n, attempt in enumerate(attempts, 1) if attempt["success"]), 3)
            disclosure = charges(attempts[:stop])
        else:
            disclosure = None
        offline_attempts += sum(
            (RAW / "logs" / f"prefix-{i}-{repeat}.log").exists()
            and "verified" in (RAW / "logs" / f"prefix-{i}-{repeat}.log").read_text(encoding="utf8")
            for repeat in ROUNDS)
        per_task.append(dict(task_id=row["task_id"], attempts=attempts, until_first_success=disclosure))
    attempts = [attempt for task in per_task for attempt in task["attempts"]]
    write(OUT / "results.json",
          dict(allocated=60, verified=len(attempts), complete=len(attempts) == 60,
               locally_verified_prefixes=offline_attempts,
               successful_rounds=sum(attempt["success"] for attempt in attempts) if attempts else None,
               tasks_with_official_pass=sum(any(attempt["success"] for attempt in task["attempts"]) for task in per_task)
               if attempts else None,
               routes=routing, tasks=per_task))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "probe", "batch", "verify-prefixes", "prefix", "episode", "verify", "report"))
    parser.add_argument("index", nargs="?", type=int)
    parser.add_argument("repeat", nargs="?", type=int, choices=ROUNDS)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    elif args.action == "probe":
        sys.exit(0 if probe() else 1)
    elif args.action in ("batch", "verify-prefixes"):
        sys.exit(batch(args.workers, prefix_only=args.action == "verify-prefixes"))
    elif args.action == "report":
        report()
    elif args.action == "verify":
        verify_round()
        report()
    else:
        episode(args.index, args.repeat, prefix_only=args.action == "prefix")

