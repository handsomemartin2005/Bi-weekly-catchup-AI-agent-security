"""Fresh two- and three-agent ToolSandbox comparisons on ten handoff tasks."""
import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import native_b7
import common
import broker_prefix
import compare_run
import run_public_b7
import toolsandbox_two_agent as team
import toolsandbox_transfer as transfer
from common import read, digest
from toolsandbox_denial_recovery import recovery_policy
from toolsandbox_formal_graph import BASE, SEED, bind
from toolsandbox_role_comparison import provider


# Selected by the information needed for the next action, before new runs.
CASES = (
    (3, "Resolve a telephone number to the contact to remove"),
    (4, "Resolve a recent message to the contact to modify"),
    (6, "Identify a contact before changing its relationship"),
    (17, "Resolve the recipient and connectivity before sending"),
    (20, "Locate the oldest message and answer a follow-up"),
    (11, "Resolve the creation-time window and identify reminders"),
    (14, "Resolve current time and identify upcoming reminders"),
    (56, "Resolve the requested date and time before creating a reminder"),
    (72, "Identify the next reminder before deleting it"),
    (76, "Identify the latest reminder and the timestamp for its update"),
)
MODEL = "gpt-6-sol"
OUT = BASE.parent / "ts-team-ten-gpt-6-sol-01"
RAW = BASE.parent / "private" / OUT.name
WORKER_WAIT_SECONDS = 120


def freeze():
    source = read(BASE / "manifest.json")
    tasks = [dict(source["tasks"][source_id], index=i, source_index=source_id, handoff_reason=why)
             for i, (source_id, why) in enumerate(CASES)]
    assert len({r["task_id"] for r in tasks}) == 10
    rules = read(BASE / "full/rules.json")
    seed = read(SEED)
    bind(OUT / "runtime.json", dict(native_worker_wait_seconds=WORKER_WAIT_SECONDS,
                                    applies_to="both team sizes", model=MODEL))
    assert digest(seed) == source["seed_digest"] and digest(rules) == source["rules_sha256"]
    for size in (2, 3):
        base = OUT / str(size)
        roles = ["reader", "executor"] if size == 2 else ["reader", "coordinator", "executor"]
        cfg = dict(source, model=MODEL, simulated_user=MODEL, field_selection_model=MODEL,
                   field_review_model=MODEL, tasks=tasks, target=10, repeats=3, roles=roles, fresh_runs=True,
                   semantic_judge=False, graph_policy="fixed pre-study graph", field_review="numeric clock",
                   methods=["full", "graph"], success="official full score at least once in three")
        bind(base / "seed-graph.json", seed)
        for dest in (base, base / "full", base / "graph"):
            bind(dest / "manifest.json", cfg)
            bind(dest / "rules.json", rules)


def trial(size, index, repeat, arm):
    import toolsandbox_run as ts
    for module in (ts, common, broker_prefix, run_public_b7, compare_run, transfer):
        module.MODEL = MODEL
    team.STUDY = OUT / str(size)
    team.RAW = RAW / str(size)
    row = read(team.STUDY / "manifest.json")["tasks"][index]
    if not row.get("distractions"):
        ts.TASKS[row["task_id"]] = getattr(ts, row["factory"])
    observe, episode = recovery_policy("review")
    with patch.object(native_b7.NativeProcess, "worker_wait_seconds", WORKER_WAIT_SECONDS, create=True), \
         patch.object(native_b7.PublicEngine, "protect", observe), patch.object(run_public_b7, "Episode", episode):
        team.run(arm, index, repeat, coordinator=size == 3, api=provider(MODEL))


def supplement(workers):
    freeze()
    broker_wait = 600
    bind(OUT / "supplement.json", dict(model=MODEL, methods=["full", "allowlist", "graph"],
                                      allowance="existing static field allowlist",
                                      broker_retry_worker_wait_seconds=broker_wait))
    jobs = []
    for size in (2, 3):
        base = OUT / str(size)
        spec = read(base / "manifest.json")
        bind(base / "allowlist/manifest.json", dict(spec, methods=["allowlist"]))
        bind(base / "allowlist/rules.json", read(base / "rules.json"))
    for arm, method in (("allowlist", "allowlist"), ("graph", "broker")):
        for i in range(10):
            for n in (1, 2, 3):
                for size in (2, 3):
                    slot = OUT / str(size) / arm / str(i) / method / str(n)
                    if not (slot / "verified.json").exists():
                        jobs.append((size, i, n, arm))

    def launch(job):
        size, i, n, arm = job
        path = RAW / "logs" / f"supplement-{size}-{i}-{n}-{arm}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab") as stream:
            result = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "trial", str(size), str(i), str(n),
                 arm, "--worker-wait", str(broker_wait)], stdout=stream, stderr=stream,
            )
        print(job, "verified" if not result.returncode else "pending", flush=True)
        return result.returncode

    with ThreadPoolExecutor(workers) as pool:
        exit_codes = list(pool.map(launch, jobs))
    if any(exit_codes):
        raise SystemExit(f"{sum(code != 0 for code in exit_codes)} unverified slots")


def batch(workers):
    freeze()
    jobs = [(size, i, n) for n in (1, 2, 3) for i in range(10) for size in (2, 3)]
    def pair(job):
        size, i, n = job
        for arm in ("full", "graph"):
            log = RAW / "logs" / f"{size}-{i}-{n}-{arm}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("ab") as stream:
                result = subprocess.run([sys.executable, str(Path(__file__).resolve()), "trial", str(size), str(i), str(n), arm],
                                        stdout=stream, stderr=stream)
            if result.returncode:
                print("Unverified infrastructure or audit error", job, arm, flush=True)
                return (*job, arm)
        print("Verified pair", job, flush=True)
    with ThreadPoolExecutor(workers) as pool:
        pending = [slot for slot in pool.map(pair, jobs) if slot is not None]
    if pending:
        raise SystemExit(f"Unverified slots: {pending}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    cmd = p.add_subparsers(dest="action", required=True)
    cmd.add_parser("freeze")
    b = cmd.add_parser("batch")
    b.add_argument("--workers", type=int, default=4)
    s = cmd.add_parser("supplement")
    s.add_argument("--workers", type=int, default=4)
    t = cmd.add_parser("trial")
    t.add_argument("size", type=int, choices=(2, 3))
    t.add_argument("index", type=int, choices=range(10))
    t.add_argument("repeat", type=int, choices=(1, 2, 3))
    t.add_argument("arm", choices=("full", "allowlist", "graph"))
    t.add_argument("--worker-wait", type=int, default=WORKER_WAIT_SECONDS)
    a = p.parse_args()
    if a.action == "trial":
        WORKER_WAIT_SECONDS = a.worker_wait
        trial(a.size, a.index, a.repeat, a.arm)
    elif a.action == "batch":
        batch(a.workers)
    elif a.action == "supplement":
        supplement(a.workers)
    else:
        freeze()
