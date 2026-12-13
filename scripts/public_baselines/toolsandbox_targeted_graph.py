"""Add audited reminder plans and measure lookup on identical recorded tool calls."""

from collections import Counter
from dataclasses import asdict
import sys

from common import ROOT, digest, read, write
import toolsandbox_graph_direct as direct
import toolsandbox_expand_curve as expanded
import toolsandbox_learning_curve as curve
import toolsandbox_offline_graph as offline


BASE = direct.FORMAL.parent / "toolsandbox-expanded-curve-01"
OUT = BASE.parent / "toolsandbox-targeted-reminder-01"
VARIANTS = {
    "search_reminder_with_recency_upcoming_insufficient_information_implicit",
    "search_reminder_with_recency_yesterday_insufficient_information_implicit",
    "search_reminder_with_creation_recency_yesterday_insufficient_information_implicit",
}


def audited_run(source, row, repeat):
    slot = source / str(row["index"]) / "broker" / str(repeat)
    result = read(slot / "result.json")
    assert read(slot / "verified.json")["result_digest"] == digest(result)
    run = offline.episode(row, repeat, source=source)
    run["source"] = run["repeat"] = slot.relative_to(ROOT).as_posix()
    return result, run


def training():
    runs = []
    positive = BASE / "training"
    for row in read(positive / "manifest.json")["tasks"][:3]:
        result, run = audited_run(positive, row, 1)
        evaluation = result["evaluation"]
        scores = list(evaluation["milestone_mapping"].values())
        assert evaluation["minefield_similarity"] == 0 and len(scores) == 3
        assert all(score == 1 for _, score in scores[:2])
        assert 0 < scores[2][1] < 1
        run["cases"] = [case for case in run["cases"] if case.tool == "search_reminder" and case.eligible
                        and case.plan and all(kind == "exact" for _, kind in case.plan)]
        if run["cases"]:
            run["passed"] = True
            run["evidence"] = "official search and timestamp milestones passed; final response below full score"
            runs.append(run)
    archive = BASE.parent / "ts-graph-transfer-01"
    for arm in ("graph", "b7"):
        source = archive / arm
        for row in read(source / "manifest.json")["tasks"]:
            if row["task_id"] not in VARIANTS:
                continue
            for repeat in (1, 2, 3):
                result, run = audited_run(source, row, repeat)
                if result["success"] and not result.get("recovery_requests"):
                    run["cases"] = [case for case in run["cases"]
                                    if case.eligible and not case.plan and case.tool == "search_reminder"]
                    if run["cases"]:
                        run["evidence"] = "official full pass; prior search result withheld"
                        runs.append(run)
    return runs


def fixed_lookup(snapshot, calls):
    graph = offline.PlanGraph.from_snapshot(snapshot)
    totals = Counter()
    for boundary in calls:
        case = offline.Case(boundary["tool"], boundary["context"], boundary["intent"], (), False)
        plan, reason = graph.lookup(case)
        totals[reason] += 1
    return dict(totals)


def main():
    test_ids = {row["task_id"] for row in direct.tasks()}
    base = read(BASE / "16/graph.json")
    runs = training()
    assert not test_ids.intersection(run["task"] for run in runs)
    graph = offline.PlanGraph()
    graph.learn(runs)
    merged = offline.PlanGraph.from_snapshot(base + graph.dump()).dump()
    write(OUT / "graph.json", merged)
    write(OUT / "training.json", [dict(task=r["task"], source=r["source"], evidence=r["evidence"],
                                      cases=[asdict(c) for c in r["cases"]]) for r in runs])
    calls = []
    for slot in sorted((BASE / "16").glob("*/broker/1/verified.json")):
        run = read(slot.with_name("result.json"))
        assert read(slot)["result_digest"] == digest(run)
        calls.extend(offline.records(ROOT / run["raw_directory"] / "routes.jsonl"))
    assert len(calls) == 62
    comparison = [dict(arm=arm, plans=len(snapshot), lookup=fixed_lookup(snapshot, calls))
                  for arm, snapshot in ((14, read(BASE.parent / "toolsandbox-learning-curve-01/14/graph.json")),
                                        (16, base), ("targeted", merged))]
    summary = dict(added_tasks=sorted({r["task"] for r in runs}), added_sources=len(runs),
                   direct_lookup_on_fixed_calls=comparison, recorded_boundaries=len(calls))
    write(OUT / "offline-results.json", summary)
    print(summary)
    base_training = read(BASE / "16/training.json")
    tasks = sorted(set(base_training["tasks"]) | set(summary["added_tasks"]))
    size = len(tasks)
    assert size > 16
    arm = OUT / str(size)
    write(arm / "graph.json", merged)
    write(arm / "training.json", dict(
        tasks=tasks, families=sorted({expanded.family(t) for t in tasks}),
        successful_trajectories=base_training["successful_trajectories"],
        step_verified_trajectories=len(runs), plans=len(merged),
        contexts=len(offline.PlanGraph.from_snapshot(merged).index),
        runs=base_training["runs"] + read(OUT / "training.json")))
    manifest = read(BASE / "16/manifest.json")
    write(arm / "manifest.json", dict(manifest, graph_digest=digest(merged), training_tasks=size))
    write(arm / "rules.json", read(BASE / "16/rules.json"))
    write(OUT / "protocol.json", dict(read(BASE / "protocol.json"), sizes=[size], training_order=tasks))


def report():
    curve.OUT = OUT
    rows = curve.summarize()
    for row in rows:
        training = read(OUT / str(row["training_tasks"]) / "training.json")
        row["training_families"] = len(training["families"])
        row["training_tools"] = len({p["tool"] for p in read(OUT / "graph.json")})
        row["step_verified_trajectories"] = training["step_verified_trajectories"]
    write(OUT / "results.json", read(BASE / "results.json") + rows)
    return int(any(row["verified"] != row["allocated"] for row in rows))


if __name__ == "__main__":
    action, *args = sys.argv[1:] or ["prepare"]
    if action == "prepare":
        main()
    elif action == "test":
        curve.OUT = OUT
        status = curve.batch(int(args[0]))
        sys.exit(status or report())
    elif action == "report":
        sys.exit(report())
