"""Summarize complete paired allocations and replay official acceptance from disk."""
import argparse
import collections
import json

from common import ROOT, read, write
from compare_run import OUT


def tally(runs):
    counts = collections.Counter()
    for run in runs:
        counts.update(run["disclosure"])
    return dict(exact=counts["exact"], masked=counts["masked"], delivered=counts["exact"] + counts["masked"],
                sensitive_exact=counts["sensitive_exact"], withheld=counts["withheld"])


def reduction(selected, full):
    a, b = tally(selected), tally(full)
    return {k: 1 - a[k] / b[k] if b[k] else None for k in ("exact", "delivered", "sensitive_exact")}


def recheck(row, run):
    import recheck as official
    raw = ROOT / run["raw_directory"]
    files = {k: ROOT / v for k, v in row["paths"].items()}
    files["result"] = OUT / str(row["index"]) / run["method"] / str(run["repeat"]) / "result.json"
    if row["benchmark"] == "ToolSandbox":
        files["final"] = raw / "trajectories/episode/execution_context.json"
        return official.toolsandbox(row, files)
    if row["benchmark"] == "AppWorld":
        files.update(final=raw / "final_state", assertions=raw / "assertions.json")
        return official.appworld(row, files)
    files.update(final=raw / "final_state.json", initial=raw / "initial_state.json", trajectory=raw / "trajectory.json")
    return official.agentdojo(row, files)


def verify_deliveries(run):
    """Match first delivery and every repeated occurrence in the provider input."""
    from public_controls import decode
    raw = ROOT / run["raw_directory"]
    events = {}
    log = raw / "disclosure.jsonl"
    for line in log.read_text(encoding="utf-8").splitlines() if log.exists() else []:
        event = json.loads(line)
        key = event["index"], event["call_id"]
        if key in events:
            raise ValueError(f"Duplicate delivery at {raw}")
        events[key] = event
    observed = {}
    log = raw / "model_calls.jsonl"
    for line in log.read_text(encoding="utf-8").splitlines() if log.exists() else []:
        call = json.loads(line)
        if call["role"].lower() != "agent":
            continue
        for i, message in enumerate(call["request"]["messages"]):
            if message["role"] != "tool":
                continue
            key = i, message["tool_call_id"]
            content = message["content"]
            if key in observed:
                if observed[key] != content:
                    raise ValueError(f"Modified delivery in repeated history at {raw}")
                continue
            observed[key] = content
            view = ([decode(b["text"], run["benchmark"]) for b in content]
                    if isinstance(content, list) else decode(content, run["benchmark"]))
            expected = [f["delivered"] for f in events[key]["fields"] if f["kind"] != "withheld"]
            def flatten(value):
                if isinstance(value, dict):
                    for child in value.values():
                        yield from flatten(child)
                elif isinstance(value, list):
                    for child in value:
                        yield from flatten(child)
                else:
                    yield value
            actual = list(flatten(view))
            # A withheld scalar uses an explicit placeholder in the text protocol.
            if not expected and all(f["kind"] == "withheld" for f in events[key]["fields"]):
                actual = [v for v in actual if v != "[withheld]" and v != "withheld"]
            if actual != expected:
                raise ValueError(f"Log does not match provider input at {raw}, message {i}")
    if set(observed) != set(events):
        raise ValueError(f"Missing or extra tool response at {raw}")


def summarize(verify):
    manifest = read(OUT / "manifest.json")
    rows = [r for r in manifest["tasks"] if not verify or r["benchmark"] == verify]
    data = {}
    prior_attempts = collections.defaultdict(list)
    for row in rows:
        for rep in range(1, manifest["repeats"] + 1):
            for method in manifest["methods"]:
                path = OUT / str(row["index"]) / method / str(rep) / "result.json"
                run = read(path)
                expected = (row["task_id"], row["benchmark"], row["initial_sha256"], method, rep, manifest["model"])
                if tuple(run[k] for k in ("task_id", "benchmark", "initial_sha256", "method", "repeat", "model")) != expected:
                    raise ValueError(f"Unpaired result: {path}")
                if verify:
                    verify_deliveries(run)
                    if run["status"] == "evaluated" and recheck(row, run) != run["success"]:
                        raise ValueError(f"Official replay mismatch: {path}")
                for archive in (path.parent / "attempts").glob("*.json"):
                    previous = read(archive)
                    if previous["raw_directory"] == run["raw_directory"]:
                        continue
                    if tuple(previous[k] for k in ("task_id", "benchmark", "initial_sha256", "method", "repeat", "model")) != expected or previous["status"] != "error":
                        raise ValueError(f"Invalid archived attempt: {archive}")
                    if verify:
                        verify_deliveries(previous)
                    prior_attempts[row["index"], rep, method].append(previous)
                data[row["index"], rep, method] = run
    if verify:
        write(OUT / "rechecked" / (verify + ".json"), dict(
            episodes=len(data), evaluated=sum(r["status"] == "evaluated" for r in data.values()),
            superseded_attempts_checked=sum(map(len, prior_attempts.values())), matched=True))
        return
    report = []
    for scope in ["all", *sorted({r["benchmark"] for r in rows})]:
        tasks = [r for r in rows if scope == "all" or r["benchmark"] == scope]
        for method, label in manifest["methods"].items():
            keys = [(row["index"], rep) for row in tasks for rep in range(1, manifest["repeats"] + 1)]
            selected = [data[i, rep, method] for i, rep in keys]
            interrupted = [attempt for i, rep in keys for attempt in prior_attempts[i, rep, method]]
            stable = [row["index"] for row in tasks if all(data[row["index"], rep, method]["success"]
                      for rep in range(1, manifest["repeats"] + 1))]
            undecided = []
            for row in tasks:
                trials = [data[row["index"], rep, method] for rep in range(1, manifest["repeats"] + 1)]
                if any(r["status"] == "error" for r in trials) and not any(
                    r["status"] == "evaluated" and not r["success"] for r in trials
                ):
                    undecided.append(row["index"])
            paired = [i for i in stable if all(data[i, rep, "full"]["success"]
                      for rep in range(1, manifest["repeats"] + 1))]
            pair_keys = [(i, r) for i, r in keys if i in paired]
            pair_runs = [data[i, r, method] for i, r in pair_keys]
            pair_full = [data[i, r, "full"] for i, r in pair_keys]
            report.append(dict(scope=scope, method=label, stable_tasks=len(stable), qualified_tasks=len(tasks),
                               unresolved_stable_tasks=len(undecided),
                               successful_runs=sum(r["success"] for r in selected), repeats=len(selected),
                               evaluated_runs=sum(r["status"] == "evaluated" for r in selected),
                               infrastructure_errors=sum(r["status"] == "error" for r in selected),
                               disclosure_all=tally(selected), paired_tasks=len(paired),
                               superseded_attempts=len(interrupted),
                               disclosure_including_retries=tally(selected + interrupted),
                               interrupted_input_tokens=sum(r["usage"].get("agent",{}).get("input_tokens",0) for r in interrupted),
                               interrupted_output_tokens=sum(r["usage"].get("agent",{}).get("output_tokens",0) for r in interrupted),
                               paired_method=tally(pair_runs), paired_full=tally(pair_full),
                               paired_reduction=reduction(pair_runs,pair_full),
                               agent_input_tokens=sum(r["usage"].get("agent",{}).get("input_tokens",0) for r in selected),
                               agent_output_tokens=sum(r["usage"].get("agent",{}).get("output_tokens",0) for r in selected),
                               recovery_requests=sum(r["recovery_requests"] for r in selected)))
    write(OUT / "summary.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", choices=["ToolSandbox", "AgentDojo", "AppWorld"])
    summarize(parser.parse_args().verify)

