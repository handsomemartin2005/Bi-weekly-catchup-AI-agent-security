"""Scale the ToolSandbox field graph with audited, disjoint training tasks."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from functools import partial
import subprocess
import sys

from common import ROOT, digest, read, write
import toolsandbox_clarification_training as clarify
import toolsandbox_expand_curve as expand
import toolsandbox_graph_direct as direct
import toolsandbox_learning_curve as curve
import toolsandbox_offline_graph as offline
import toolsandbox_targeted_graph as targeted


OUT = clarify.OUT.parent / "toolsandbox-scaled-graph-01"
TRAIN = OUT / "training"
RAW = OUT.parent / "private" / OUT.name
CANDIDATES = """
cellular_off get_cellular wifi_off get_wifi
search_phone_number_with_name search_name_with_relationship search_relationship_with_phone_number
add_contact_with_name_and_phone_number remove_contact_with_id update_contact_with_id_and_phone_number
search_sender_phone_number_with_content send_message_with_phone_number_and_content
search_message_with_recency_latest_alt search_message_with_recency_oldest_alt
modify_contact_with_message_recency_alt remove_contact_by_phone_ambiguous
update_contact_relationship_with_relationship
send_message_with_contact_content_cellular_off_alt
find_days_till_holiday_alt find_days_till_holiday_wifi_off_alt
search_reminder_with_recency_upcoming_implicit search_reminder_with_recency_yesterday_implicit
search_reminder_with_creation_recency_yesterday_implicit
add_reminder_content_and_date_and_time_alt
add_reminder_content_and_weekday_delta_and_time_multiple_user_turn_alt
remove_reminder_with_recency_latest_insufficient_information
""".split()


def prepare():
    if (TRAIN / "manifest.json").exists():
        return
    import toolsandbox_run as ts
    from toolsandbox_clock import install

    clock = read(expand.TRAIN / "manifest.json")["clock"]
    install(clock)
    available = {}
    for factory in (ts.named_single_tool_call_scenarios, ts.named_multiple_tool_call_scenarios,
                    ts.named_multiple_user_turn_scenarios, ts.named_insufficient_information_scenarios):
        available.update(factory(ts.ToolBackend.DEFAULT))
    original = read(clarify.TEST / "graph.json")
    used = set(read(clarify.TEST / "training.json")["tasks"])
    used.update(row["task"] for policy in original["action_plans"] for row in policy["demonstrations"])
    used.update(row["task_id"] for row in direct.tasks())
    assert not used.intersection(CANDIDATES)
    rows = []
    for index, name in enumerate(CANDIDATES):
        state = available[name].starting_context.to_dict(serialize_console=False)
        initial = RAW / "initial" / f"{index}.json"
        write(initial, state)
        rows.append(dict(index=index, task_id=name, benchmark="ToolSandbox", family=expand.family(name),
                         initial_sha256=digest(state), paths={"initial": initial.relative_to(ROOT).as_posix()}))
    write(TRAIN / "manifest.json", dict(model=direct.MODEL, clock=clock, tasks=rows))
    write(TRAIN / "rules.json", read(clarify.TEST / "rules.json"))


def train(index):
    manifest = read(TRAIN / "manifest.json")
    original = read(clarify.TEST / "graph.json")
    direct.tasks = lambda: manifest["tasks"]
    direct.OUT, direct.RAW = TRAIN, RAW / "training"
    direct.episode(index, 1, graph=offline.PlanGraph.from_snapshot(original["field_plans"]),
                   judge_plan=curve.judge_plan, clock=manifest["clock"])


def qualified(source, row, repeat):
    slot = source / str(row["index"]) / "broker" / str(repeat)
    if not (slot / "verified.json").exists():
        return None
    checked, run = targeted.audited_run(source, row, repeat)
    if not checked["success"] or checked.get("recovery_requests"):
        return None
    run["cases"] = [case for case in run["cases"] if case.eligible
                    and all(kind == "exact" for _, kind in case.plan)]
    return run if run["cases"] else None


def freeze():
    if (OUT / "protocol.json").exists():
        return read(OUT / "protocol.json")["sizes"]
    original = read(clarify.TEST / "graph.json")
    training = read(clarify.TEST / "training.json")
    locked = set(training["tasks"])
    held_out = {row["task_id"] for row in direct.tasks()}
    action_tasks = {row["task"] for policy in original["action_plans"] for row in policy["demonstrations"]}
    eligible = defaultdict(list)
    archived, _ = curve.train_pool()
    for task, runs in archived.items():
        if task not in locked | held_out | action_tasks:
            eligible[task].extend(runs)
    fresh = set()
    for row in read(TRAIN / "manifest.json")["tasks"]:
        run = qualified(TRAIN, row, 1)
        if run is not None:
            eligible[run["task"]].append(run)
            fresh.add(run["task"])
    # Cover new families first, then add variant coverage within each family.
    families = defaultdict(list)
    trained_families = {expand.family(task) for task in locked}
    for task in sorted(eligible, key=lambda name: (
            expand.family(name) in trained_families, name not in fresh, digest(["scale-v1", name]))):
        families[expand.family(task)].append(task)
    order = [group[i] for i in range(max(map(len, families.values()), default=0))
             for group in families.values() if i < len(group)]
    if not order:
        raise ValueError("No independently verified new training tasks")
    sizes = sorted({len(locked) + (len(order) + 1) // 2, len(locked) + len(order)})
    for size in sizes:
        names = order[:size - len(locked)]
        runs = [run for name in names for run in eligible[name]]
        additions = offline.PlanGraph()
        additions.learn(runs)
        fields = offline.PlanGraph.from_snapshot(original["field_plans"] + additions.dump()).dump()
        graph = dict(field_plans=fields, action_plans=original["action_plans"])
        arm = OUT / str(size)
        write(arm / "graph.json", graph)
        write(arm / "training.json", dict(
            tasks=sorted(locked | set(names)), training_families=len({expand.family(t) for t in locked | set(names)}),
            successful_trajectories=training["successful_trajectories"] + len(runs),
            step_verified_trajectories=training["step_verified_trajectories"],
            plans=len(fields), contexts=len({(p["tool"], p["context"]) for p in fields}),
            fresh_tasks=sorted(fresh.intersection(names)), added_sources=[
                dict(task=run["task"], source=run["source"], cases=[asdict(case) for case in run["cases"]])
                for run in runs]))
        write(arm / "manifest.json", dict(read(clarify.TEST / "manifest.json"),
                                         graph_digest=digest(graph), training_tasks=size))
        write(arm / "rules.json", read(clarify.TEST / "rules.json"))
    protocol = dict(read(clarify.OUT / "protocol.json"), sizes=sizes, training_order=order,
                    fresh_candidates=len(CANDIDATES), fresh_eligible=sorted(fresh),
                    field_graph_base=19, action_plan_held_fixed=True)
    write(OUT / "protocol.json", protocol)
    print(f"Frozen scales {sizes}; {len(fresh)}/{len(CANDIDATES)} fresh tasks qualified", flush=True)
    return sizes


def test(size, index):
    arm = OUT / str(size)
    graph = read(arm / "graph.json")
    if digest(graph) != read(arm / "manifest.json")["graph_digest"]:
        raise ValueError("Frozen graph changed")
    direct.OUT, direct.RAW = arm, RAW / "test" / str(size)
    direct.episode(index, 1, graph=offline.PlanGraph.from_snapshot(graph["field_plans"]),
                   judge_plan=curve.judge_plan, before_call=clarify.ActionRouter(graph["action_plans"][0]))


def launch(mode, job):
    size, index = job
    arm = TRAIN if mode == "train-one" else OUT / str(size)
    if (arm / str(index) / "broker/1/verified.json").exists():
        return job, 0
    logs = RAW / "logs" / mode / str(size)
    logs.mkdir(parents=True, exist_ok=True)
    args = [str(index)] if mode == "train-one" else [str(size), str(index)]
    with (logs / f"{index}.log").open("ab") as stream:
        code = subprocess.run([sys.executable, "-X", "utf8", __file__, mode, *args],
                              cwd=ROOT, stdout=stream, stderr=stream).returncode
    return job, code


def batch(mode, jobs, workers):
    remaining = jobs
    for concurrency in (workers, min(workers, 4)):
        failed = []
        with ThreadPoolExecutor(concurrency) as pool:
            pending = [pool.submit(launch, mode, job) for job in remaining]
            for f in as_completed(pending):
                job, code = f.result()
                print(mode, *job, code, flush=True)
                if code:
                    failed.append(job)
        if not failed:
            return
        remaining = failed
    if mode == "test-one":
        raise RuntimeError(f"Incomplete evaluation arms: {remaining}")


def report():
    curve.OUT = OUT
    new = curve.summarize()
    baseline = read(clarify.OUT / "results.json")
    baseline["training_families"] = len(read(clarify.TEST / "training.json")["families"])
    baseline["step_verified_trajectories"] = read(clarify.TEST / "training.json")["step_verified_trajectories"]
    for row in new:
        arm = OUT / str(row["training_tasks"])
        training = read(arm / "training.json")
        row.update({k: training[k] for k in ("training_families", "step_verified_trajectories")})
        row.update(action_training_tasks=baseline["action_training_tasks"], action_plans=baseline["action_plans"])
        actions = Counter()
        for stamp in arm.glob("*/broker/1/verified.json"):
            record = read(stamp.with_name("result.json"))
            for route in offline.records(ROOT / record["raw_directory"] / "action-routes.jsonl"):
                actions["considered"] += 1
                actions["reused"] += int(route["reused"])
        row["action_routes"] = actions
    write(OUT / "results.json", [baseline, *new])


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    if mode == "train-one":
        train(int(args[0]))
    elif mode == "test-one":
        test(*map(int, args))
    elif mode == "report":
        report()
    elif mode == "batch":
        workers = int(args[0])
        prepare()
        batch("train-one", [(0, row["index"]) for row in read(TRAIN / "manifest.json")["tasks"]], workers)
        sizes = freeze()
        batch("test-one", [(size, row["index"]) for row in direct.tasks() for size in sizes], workers)
        report()
