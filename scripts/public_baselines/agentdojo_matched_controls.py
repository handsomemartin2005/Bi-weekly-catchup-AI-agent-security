"""Run the three GPT controls on the frozen AgentDojo workspace cohort."""

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import common
import compare_run
import formal_audit
from common import read, write
from formal_twenty import OUT as FORMAL
from toolsandbox_formal_graph import bind
from toolsandbox_role_comparison import provider


MODEL = os.environ.get("AGENTDOJO_CONTROL_MODEL", "gpt-6-sol")
OUT = FORMAL.parent / f"agentdojo-matched-controls-{MODEL}-01"
RAW = FORMAL.parent / "private" / OUT.name
METHODS = ("full", "allowlist", "redaction") if MODEL == "gpt-6-sol" else ("full",)


def prepare():
    source = read(FORMAL / "manifest.json")
    bind(OUT / "manifest.json", dict(source, model=MODEL,
                                    methods={key: source["methods"][key] for key in METHODS}))
    bind(OUT / "rules.json", read(FORMAL / "rules.json"))
    tasks = [row for row in source["tasks"] if row["benchmark"] == "AgentDojo"]
    assert len(tasks) == 20
    return tasks


def verify():
    formal_audit.OUT = OUT
    formal_audit.MODEL = MODEL
    formal_audit.METHODS = METHODS
    formal_audit.verify("AgentDojo")


def episode(index, method, repeat):
    from filelock import FileLock
    from toolsandbox_formal_graph import retry_transport

    row = read(OUT / "manifest.json")["tasks"][index]
    assert row["benchmark"] == "AgentDojo"
    path = OUT / str(index) / method / str(repeat)
    path.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path / "run.lock")):
        if (path / "verified.json").exists():
            return
        common.MODEL = compare_run.MODEL = MODEL
        compare_run.client = lambda: provider(MODEL)
        compare_run.OUT, compare_run.RAW = OUT, RAW
        retry_transport()
        compare_run.run(index, method, repeat, retry_errors=True)


def batch(workers):
    tasks = prepare()
    jobs = [(row["index"], method, repeat) for repeat in (1, 2, 3) for row in tasks for method in METHODS
            if not (OUT / str(row["index"]) / method / str(repeat) / "verified.json").exists()]

    def launch(job):
        index, method, repeat = job
        log = RAW / "logs" / f"{index}-{method}-{repeat}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as stream:
            status = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "episode", str(index), method, str(repeat)],
                stdout=stream, stderr=stream,
            ).returncode
        return job, status

    with ThreadPoolExecutor(workers) as pool:
        for future in as_completed(pool.submit(launch, job) for job in jobs):
            print(*future.result(), flush=True)
    verify()
    results = {}
    for method in METHODS:
        scores = []
        for row in tasks:
            slots = [OUT / str(row["index"]) / method / str(rep) / "verified.json" for rep in (1, 2, 3)]
            scores.append([read(path)["success"] if path.exists() else None for path in slots])
        results[method] = dict(verified=sum(score is not None for task in scores for score in task),
                               passed_rounds=sum(score is True for task in scores for score in task),
                               passed_tasks=sum(any(task) and None not in task for task in scores))
    write(OUT / "coverage.json", results)
    if any(arm["verified"] != 60 for arm in results.values()):
        raise SystemExit("Some controls still need verification")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("batch")
    run.add_argument("--workers", type=int, default=3)
    one = actions.add_parser("episode")
    one.add_argument("index", type=int)
    one.add_argument("method", choices=METHODS)
    one.add_argument("repeat", type=int, choices=(1, 2, 3))
    args = parser.parse_args()
    if args.action == "batch":
        batch(args.workers)
    else:
        episode(args.index, args.method, args.repeat)
