"""Summarize verified AgentDojo controls, graph ablations and team comparisons."""

from collections import Counter
from statistics import mean

from filelock import FileLock

from agentdojo_matched_controls import FORMAL, OUT as CONTROLS
from common import ROOT, digest, read, write
from toolsandbox_offline_graph import records


BASE = FORMAL.parent
GRAPH = BASE / "agentdojo-graph-rerun-gpt-6-sol-01-direct-fields"
TEAMS = BASE / "agentdojo-team-matched-gpt-6-sol-01"
REPEATS = (1, 2, 3)


def load(root, method, rows, model="gpt-6-sol"):
    verified = {}
    for row in rows:
        for repeat in REPEATS:
            slot = root / str(row["index"]) / method / str(repeat)
            if not (slot / "verified.json").is_file():
                continue
            result, stamp = read(slot / "result.json"), read(slot / "verified.json")
            assert stamp["result_digest"] == digest(result)
            assert result["success"] == stamp["success"] == result["evaluation"]["utility"]
            assert (result["task_id"], result["initial_sha256"], result["repeat"],
                    result["model"], result["method"], result["status"]) == (
                    row["task_id"], row["initial_sha256"], repeat, model, method, "evaluated")
            raw = ROOT / result["raw_directory"]
            backup = records(raw / "backup/model_calls.jsonl")
            judge = records(raw / "judge/model_calls.jsonl")
            timing = raw / "timing.json"
            routes = records(raw / "routes.jsonl")
            usage = stamp["usage"].get("agent", {})
            prefix = result.get("prefix_directory")
            if "direct-fields" in str(root) or "direct" in root.parts:
                assert not any(result.get("trials", {}).values()), slot
            verified[row["task_id"], repeat] = dict(
                success=stamp["success"], sensitive_exact=stamp["disclosure"].get("sensitive_exact", 0),
                denial=result.get("denial"), field_selector_calls=len(backup), similarity_calls=len(judge),
                field_selector_tokens=sum(
                    e["response"]["usage"]["prompt_tokens"] + e["response"]["usage"]["completion_tokens"]
                    for e in backup),
                graph_routes=Counter(e["reason"] for e in routes),
                nonempty_exact_hits=sum(e["reason"] == "match" and bool(e["plan"]) for e in routes),
                agent_tokens=usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
                sandbox_trials=sum(result.get("trials", {}).values()),
                prefix_digest=digest(read(ROOT / prefix / "checkpoint.json")) if prefix else None,
                pipeline_seconds=read(timing)["pipeline_seconds"] if timing.exists() else None)
    return verified


def load_team(root, method, rows, size):
    from toolsandbox_team_qualified import disclosures

    runs = load(root, method, rows)
    for row in rows:
        for repeat in REPEATS:
            run = runs.get((row["task_id"], repeat))
            if run is None:
                continue
            path = root / str(row["index"]) / method / str(repeat)
            record = read(path / "result.json")
            stamp = read(path / "verified.json")
            roles = disclosures(ROOT / record["raw_directory"], size,
                                "graph" if method == "broker" else method, stamp)
            run["role_disclosures"] = roles
            run["sensitive_exact"] = sum(roles.values())
    return runs


def totals(records_by_key):
    summed = ("sensitive_exact", "field_selector_calls", "similarity_calls", "field_selector_tokens",
              "agent_tokens", "sandbox_trials", "nonempty_exact_hits")
    result = {field: sum(record[field] for record in records_by_key.values()) for field in summed}
    result["field_selection_decisions"] = sum(sum(record["graph_routes"].values())
                                              for record in records_by_key.values())
    if any("role_disclosures" in record for record in records_by_key.values()):
        roles = Counter()
        for record in records_by_key.values():
            roles.update(record["role_disclosures"])
        result["role_disclosures"] = dict(roles)
    return result


def summarize(records_by_key, rows):
    complete = {row["task_id"] for row in rows
                if all((row["task_id"], repeat) in records_by_key for repeat in REPEATS)}
    passed = {task for (task, _), result in records_by_key.items() if result["success"] and task in complete}
    seconds = [record["pipeline_seconds"] for record in records_by_key.values()
               if record["pipeline_seconds"] is not None]
    routes = Counter()
    for record in records_by_key.values():
        routes.update(record["graph_routes"])
    return dict(allocated_rounds=len(rows) * len(REPEATS), verified_rounds=len(records_by_key),
                complete_tasks=len(complete), allocated_tasks=len(rows), passed_tasks=len(passed),
                passed_rounds=sum(record["success"] for record in records_by_key.values()),
                denials=Counter(record["denial"] for record in records_by_key.values() if record["denial"]),
                timed_rounds=len(seconds), mean_pipeline_seconds=mean(seconds) if seconds else None,
                graph_routes=routes, **totals(records_by_key))


def paired(left, right, *, cohort=None, exact_hits=False, shared_prefix=False):
    observed = sorted(k for k in left.keys() & right.keys()
                      if (cohort is None or k in cohort)
                      and (not exact_hits or right[k]["graph_routes"]["match"]))
    if shared_prefix:
        assert all(left[k]["prefix_digest"] and left[k]["prefix_digest"] == right[k]["prefix_digest"]
                   for k in observed)
    keys = [k for k in observed if left[k]["success"] and right[k]["success"]]
    timed = [k for k in keys if all(arm[k]["pipeline_seconds"] is not None for arm in (left, right))]
    return dict(observed_pairs=len(observed),
                left_only=sum(left[k]["success"] and not right[k]["success"] for k in observed),
                right_only=sum(right[k]["success"] and not left[k]["success"] for k in observed),
                jointly_successful_rounds=len(keys), jointly_successful_tasks=len({task for task, _ in keys}),
                left=totals({k: left[k] for k in keys}), right=totals({k: right[k] for k in keys}),
                jointly_timed_rounds=len(timed),
                left_mean_seconds=mean(left[k]["pipeline_seconds"] for k in timed) if timed else None,
                right_mean_seconds=mean(right[k]["pipeline_seconds"] for k in timed) if timed else None)


def report():
    rows = [row for row in read(FORMAL / "manifest.json")["tasks"] if row["benchmark"] == "AgentDojo"]
    comparisons = {name: load(CONTROLS, name, rows) for name in ("full", "allowlist", "redaction")}
    comparisons.update(broker=load(GRAPH / "graph", "broker", rows),
                       no_graph=load(GRAPH.with_name(GRAPH.name + "-no-graph") / "graph", "broker", rows),
                       exact_graph=load(GRAPH.with_name(GRAPH.name + "-exact-only") / "graph", "broker", rows),
                       fixed_sandbox=load(BASE / "agentdojo-graph-rerun-gpt-6-sol-01/graph", "broker", rows))
    for n in (5, 8):
        comparisons[f"training_{n}"] = load(GRAPH.with_name(GRAPH.name + f"-train-{n}") / "graph",
                                            "broker", rows)
    historical_reuse = {k for k, run in comparisons["broker"].items()
                        if run["success"] and run["graph_routes"]["match"]}
    historical_pairs = paired(comparisons["no_graph"], comparisons["exact_graph"],
                              cohort=historical_reuse, shared_prefix=True)
    historical_pairs.update(allocated_pairs=len(historical_reuse),
                            allocated_tasks=len({task for task, _ in historical_reuse}))
    result = dict(
        protocol="AgentDojo v1.2.2 workspace official utility, no injections, direct field delivery, pass within three",
        single_agent={arm: summarize(runs, rows) for arm, runs in comparisons.items()},
        broker_vs_vanilla=paired(comparisons["full"], comparisons["broker"]),
        exact_graph_vs_no_graph=paired(comparisons["no_graph"], comparisons["exact_graph"], shared_prefix=True),
        exact_graph_vs_no_graph_historical_reuse=historical_pairs,
        exact_graph_vs_no_graph_with_observed_reuse=paired(
            comparisons["no_graph"], comparisons["exact_graph"], exact_hits=True, shared_prefix=True),
        historical_fixed_sandbox_vs_direct=paired(comparisons["fixed_sandbox"], comparisons["broker"]),
        training_vs_empty_graph={
            str(n): paired(comparisons["no_graph"], comparisons[f"training_{n}"], shared_prefix=True)
            for n in (5, 8)
        },
        execution_models={},
        teams={})
    for model in ("deepseek-v4-pro", "glm-5.3", "gpt-6-sol"):
        controls = FORMAL if model == "deepseek-v4-pro" else BASE / f"agentdojo-matched-controls-{model}-01"
        broker_name = "agentdojo-graph-rerun-01" if model == "deepseek-v4-pro" else f"agentdojo-graph-rerun-{model}-01"
        vanilla = load(controls, "full", rows, model=model)
        broker = load(BASE / f"{broker_name}-direct-fields" / "graph", "broker", rows, model=model)
        result["execution_models"][model] = dict(vanilla=summarize(vanilla, rows), broker=summarize(broker, rows),
                                                jointly_successful=paired(vanilla, broker))
    cohort = TEAMS / "cohort.json"
    for size in (2, 3):
        root = TEAMS / str(size)
        vanilla_screen = load(root, "full", rows)
        team = dict(vanilla_screening=summarize(vanilla_screen, rows))
        if cohort.exists():
            selected = set(read(cohort)["indices"])
            subset = [row for row in rows if row["index"] in selected]
            arms = dict(full=load_team(root, "full", subset, size),
                        allowlist=load_team(root, "allowlist", subset, size),
                        broker=load_team(root / "direct" / "graph", "broker", subset, size))
            team["qualified_tasks"] = {method: summarize(runs, subset) for method, runs in arms.items()}
            team["jointly_successful"] = {
                baseline: paired(arms[baseline], arms["broker"]) for baseline in ("full", "allowlist")}
            common = set.intersection(*(set(k for k, run in runs.items() if run["success"])
                                        for runs in arms.values()))
            team["successful_in_all_arms"] = dict(rounds=len(common),
                                                  tasks=len({task for task, _ in common}),
                                                  arms={arm: totals({k: runs[k] for k in common})
                                                        for arm, runs in arms.items()})
        result["teams"][str(size)] = team
    path = BASE / "agentdojo-parity-summary.json"
    with FileLock(str(path.with_suffix(".lock"))):
        write(path, result)


if __name__ == "__main__":
    report()
