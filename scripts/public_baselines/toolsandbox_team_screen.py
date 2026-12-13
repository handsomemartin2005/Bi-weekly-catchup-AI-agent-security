"""Expand the ToolSandbox team vanilla cohort with verified baseline runs."""
import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import toolsandbox_team_ten as team
from common import digest, read, write
from toolsandbox_formal_graph import BASE, bind

OUT = team.OUT.with_name("ts-team-vanilla-screen-gpt-6-sol-01")
RAW = team.RAW.with_name(OUT.name)
SOURCE = team.OUT
TARGET = 10
REPEATS = (1, 2, 3)
SIZES = (2, 3)
FIRST_BATCH = (5, 25, 61, 50, 80, 65, 63, 73, 94, 28, 68, 75, 91, 79, 30, 88, 62)


def freeze():
    source = read(BASE / "manifest.json")
    existing = read(SOURCE / "2/manifest.json")["tasks"]
    seen = {row["task_id"] for row in existing}
    rows = []
    for i in dict.fromkeys((*FIRST_BATCH, *range(len(source["tasks"])))):
        row = source["tasks"][i]
        if row["task_id"] in seen or (i not in FIRST_BATCH and not row["task_id"].startswith(
            ("add_reminder", "modify_reminder", "remove_reminder", "modify_contact",
             "search_reminder", "search_message", "send_message_with_contact", "find_days_till_holiday")
        )):
            continue
        rows.append(dict(row, index=len(rows), source_index=i))
        seen.add(row["task_id"])
    for size in SIZES:
        spec = dict(read(SOURCE / str(size) / "manifest.json"), tasks=rows, target=TARGET, methods=["full"])
        for base in (OUT / str(size), OUT / str(size) / "full"):
            bind(base / "manifest.json", spec)
            bind(base / "rules.json", read(SOURCE / str(size) / "rules.json"))
    return rows


def score(root, size, row, rep):
    slot = root / str(size) / "full" / str(row["index"]) / "full" / str(rep)
    if not (slot / "verified.json").is_file():
        return None
    result, stamp = read(slot / "result.json"), read(slot / "verified.json")
    assert digest(result) == stamp["result_digest"]
    assert (result["task_id"], result["initial_sha256"], result["repeat"], result["model"],
            result["method"], result["status"]) == (
                row["task_id"], row["initial_sha256"], rep, team.MODEL, "full", "evaluated")
    assert stamp["score"] == result["evaluation"]["similarity"]
    assert result["success"] == (stamp["score"] == 1)
    return stamp["score"]


def snapshot(rows):
    groups = {}
    for size in SIZES:
        measured = []
        for root, cohort in ((SOURCE, read(SOURCE / str(size) / "manifest.json")["tasks"]), (OUT, rows)):
            for row in cohort:
                scores = [score(root, size, row, rep) for rep in REPEATS]
                if any(value is not None for value in scores):
                    measured.append(dict(task=row["task_id"], study=root.name, scores=scores))
        passed = [row["task"] for row in measured if None not in row["scores"] and 1 in row["scores"]]
        groups[str(size)] = dict(passed=passed, attempted=len(measured),
                                completed=sum(None not in row["scores"] for row in measured), tasks=measured)
    shared = sorted(set(groups["2"]["passed"]) & set(groups["3"]["passed"]))
    write(OUT / "screening.json", dict(model=team.MODEL, target=TARGET, groups=groups, shared=shared))
    return groups


def screen(workers):
    rows = freeze()
    groups = snapshot(rows)
    def launch(job):
        size, row, rep = job
        index = row["index"]
        log = RAW / "logs" / f"{size}-{index}-{rep}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            with log.open("ab") as stream:
                run = subprocess.run([sys.executable, __file__, "trial", str(size), str(index), str(rep)],
                                     stdout=stream, stderr=stream)
            if run.returncode == 0 and score(OUT, size, row, rep) is not None:
                break
        print(size, row["task_id"], rep, score(OUT, size, row, rep), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(rows), 3):
            active = [size for size in SIZES if len(groups[str(size)]["passed"]) < TARGET]
            if not active:
                break
            jobs = [(size, row, rep) for row in rows[start:start+3] for rep in REPEATS for size in active
                    if score(OUT, size, row, rep) is None]
            for job in as_completed(pool.submit(launch, job) for job in jobs):
                job.result()
                groups = snapshot(rows)
    if any(len(group["passed"]) < TARGET for group in groups.values()):
        raise SystemExit("Candidate pool exhausted or some slots lack verification")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    cmds = parser.add_subparsers(dest="action", required=True)
    run = cmds.add_parser("screen")
    run.add_argument("--workers", type=int, default=5)
    trial = cmds.add_parser("trial")
    trial.add_argument("size", type=int, choices=SIZES)
    trial.add_argument("index", type=int)
    trial.add_argument("repeat", type=int, choices=REPEATS)
    cmds.add_parser("status")
    args = parser.parse_args()
    if args.action == "trial":
        team.OUT, team.RAW = OUT, RAW
        team.trial(args.size, args.index, args.repeat, "full")
    elif args.action == "status":
        groups = snapshot(freeze())
        for size, group in groups.items():
            print(size, len(group["passed"]), group["completed"], group["attempted"])
    else:
        screen(args.workers)
