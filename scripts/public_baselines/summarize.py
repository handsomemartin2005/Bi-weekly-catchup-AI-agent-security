"""Summarize one screening batch, keeping failed and missing trials visible."""
import argparse
import json
from collections import Counter, defaultdict
from hashlib import file_digest

from common import MODEL, RESULTS, ROOT, digest, read, write


def episode_index(folder, run):
    """Resolve recorded artifacts and count actual provider usage by role."""
    benchmark, task = run["benchmark"], run["task_id"]
    raw = ROOT / run.get("raw_directory", folder)
    paths = {"result": folder / "result.json", "requests_and_schemas": raw / "model_calls.jsonl"}
    if benchmark == "ToolSandbox":
        official = folder / run.get("trajectory_subdirectory", f"trajectories/{task}")
        paths.update(initial=folder.parent / "initial_state.json", trajectory=official / "conversation.json",
                     final=official / "execution_context.json", schema=folder / "tool_schema.json")
        initial_hash = digest(read(paths["initial"]))
    elif benchmark == "AppWorld":
        paths.update(initial=raw.parent / "initial_state", bases=raw.parent / "base_db_hashes.json",
                     final=raw / "final_state", trajectory=raw / "trajectory.json",
                     schema=raw / "schema.json", assertions=raw / "evaluation.json")
        checksums = {}
        for file in paths["initial"].iterdir():
            if file.is_file():
                with file.open("rb") as stream:
                    checksums[file.name] = file_digest(stream, "sha256").hexdigest()
        initial_hash = digest([read(paths["bases"]), checksums])
    elif benchmark == "AgentDojo":
        paths.update(initial=raw / "initial_state.json", instruction=raw / "instruction.json",
                     trajectory=raw / "trajectory.json", final=raw / "final_state.json")
        initial_hash = digest(read(paths["initial"]))
    else:
        raise ValueError(f"Unsupported benchmark {benchmark}")
    if initial_hash != run["initial_sha256"]:
        raise ValueError(f"Initial state changed: {folder}")
    for path in paths.values():
        if not path.exists():
            raise FileNotFoundError(path)
    usage = defaultdict(Counter)
    with paths["requests_and_schemas"].open(encoding="utf-8") as stream:
        for line in stream:
            call = json.loads(line)
            if call["response"]["model"] != MODEL:
                raise ValueError(f"Model changed: {folder}")
            counts = call["response"]["usage"]
            calls = call["response"]["choices"][0]["message"].get("tool_calls") or []
            usage[call["role"].lower()].update(model_calls=1, requested_tool_calls=len(calls),
                                               prompt_tokens=counts["prompt_tokens"],
                                               completion_tokens=counts["completion_tokens"])
    if not usage["agent"]["model_calls"]:
        raise ValueError(f"Missing agent calls: {folder}")
    return {"benchmark": benchmark, "task_id": task, "repeat": run["repeat"],
            "success": run["success"], "initial_sha256": initial_hash, "usage_by_role": usage,
            "paths": {k: p.relative_to(ROOT).as_posix() for k, p in paths.items()}}


def summarize(batch):
    candidates = read(batch / "candidates.json")
    rows = []
    episodes = []
    for benchmark, tasks in candidates.items():
        for task in tasks:
            folder = batch / benchmark / task
            runs = []
            for repeat in range(1, 4):
                path = folder / str(repeat) / "result.json"
                if not path.exists():
                    continue
                record = read(path)
                expected = (benchmark, task, repeat, MODEL, "Full Tool Response")
                actual = tuple(record[key] for key in ("benchmark", "task_id", "repeat", "model", "method"))
                if actual != expected:
                    raise ValueError(f"Mismatched allocation in {path}")
                runs.append(record)
                if record["status"] == "evaluated":
                    episodes.append(episode_index(path.parent, record))
            hashes = {run["initial_sha256"] for run in runs}
            successes = sum(run["status"] == "evaluated" and run["success"] is True for run in runs)
            rows.append(dict(benchmark=benchmark, task_id=task, repeats=len(runs), successes=successes,
                             initial_sha256=sorted(hashes), qualified=successes == 3 and len(hashes) == 1,
                             results=[str((folder / str(r["repeat"]) / "result.json").relative_to(batch).as_posix())
                                      for r in runs]))
    write(batch / "screening.json", rows)
    write(batch / "qualified.json", [row for row in rows if row["qualified"]])
    write(batch / "episodes.json", episodes)
    return rows


def summarize_study(study):
    """Combine preselected batches without counting a task twice."""
    rows = []
    seen = set()
    for name, benchmarks in read(study)["batches"].items():
        for row in summarize(RESULTS / name):
            if row["benchmark"] not in benchmarks:
                continue
            key = row["benchmark"], row["task_id"]
            if key in seen:
                raise ValueError(f"Duplicate task in study: {key}")
            seen.add(key)
            rows.append(dict(row, batch=name))
    if any(row["repeats"] != 3 for row in rows):
        raise ValueError("Study allocations are incomplete; use --batch for partial screening")
    write(study.parent / "baseline_tasks.json", {
        "model": MODEL, "candidates": rows,
        "main_3_of_3": [[r["benchmark"], r["task_id"]] for r in rows if r["qualified"]],
        "at_least_one_success": [[r["benchmark"], r["task_id"]] for r in rows if r["successes"]]
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--batch", default="pilot-01")
    mode.add_argument("--study", action="store_true")
    args = parser.parse_args()
    if args.study:
        summarize_study(RESULTS / "study.json")
    else:
        summarize(RESULTS / args.batch)

