"""Collect diverse official training tasks and extend the fixed-test learning curve."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import subprocess
import sys

from common import ROOT, digest, read, write
import toolsandbox_graph_direct as direct
import toolsandbox_learning_curve as curve
import toolsandbox_offline_graph as offline


BASE = curve.OUT
OUT = BASE.parent / "toolsandbox-expanded-curve-01"
TRAIN = OUT / "training"
RAW = OUT.parent / "private" / OUT.name
NAMES = """
search_reminder_with_recency_upcoming
search_reminder_with_recency_yesterday
search_reminder_with_creation_recency_yesterday
search_reminder_with_recency_upcoming_insufficient_information_implicit
search_reminder_with_recency_yesterday_insufficient_information_implicit
search_reminder_with_creation_recency_yesterday_insufficient_information
modify_reminder_with_recency_latest_alt
modify_reminder_with_recency_latest_insufficient_information
modify_contact_with_message_recency
modify_contact_with_message_recency_multiple_user_turn
search_message_with_recency_latest
search_message_with_recency_oldest
send_message_with_contact_content_cellular_off
""".split()
EXTRA = """
turn_on_wifi_low_battery_mode
turn_on_location_low_battery_mode
search_name_with_relationship
remove_contact_by_phone
send_message_with_phone_number_and_content
find_temperature
find_current_city_low_battery_mode_insufficient_information
""".split()


def family(name):
    name = re.sub(r"_\d+_distraction_tools$", "", name)
    return re.sub(r"_(?:multiple_user_turn|implicit|alt)(?=_|$)", "", name)


def prepare():
    import toolsandbox_run as ts
    from toolsandbox_clock import install

    if (TRAIN / "manifest.json").exists():
        return
    test = direct.tasks()
    sample = read(direct.FORMAL / str(test[0]["index"]) / "full/1/result.json")
    clock = offline.records(ROOT / sample["raw_directory"] / "model_calls.jsonl")[0]["response"]["created"]
    install(clock)
    held_out = {row["task_id"] for row in test}
    old = set(read(BASE / "14/training.json")["tasks"])
    pool = {}
    for factory in (ts.named_multiple_tool_call_scenarios, ts.named_multiple_user_turn_scenarios,
                    ts.named_single_tool_call_scenarios, ts.named_insufficient_information_scenarios):
        pool.update(factory(ts.ToolBackend.DEFAULT))
    excluded_tools = {"search_lat_lon", "search_location_around_lat_lon", "search_weather_around_lat_lon",
                      "search_stock", "convert_currency"}
    rows = []
    for name in NAMES + EXTRA:
        if name not in pool or name in held_out or name in old:
            continue
        scenario = pool[name]
        if excluded_tools.intersection(scenario.starting_context.tool_allow_list or []):
            continue
        state = scenario.starting_context.to_dict(serialize_console=False)
        index = len(rows)
        path = RAW / "initial" / f"{index}.json"
        write(path, state)
        rows.append(dict(index=index, benchmark="ToolSandbox", task_id=name, family=family(name),
                         initial_sha256=digest(state), paths={"initial":path.relative_to(ROOT).as_posix()}))
    write(TRAIN / "manifest.json", dict(model=direct.MODEL, clock=clock, tasks=rows))
    write(TRAIN / "rules.json", read(direct.FORMAL / "rules.json"))
    print("training tasks", len(rows), flush=True)


def train(index):
    manifest = read(TRAIN / "manifest.json")
    direct.tasks = lambda: manifest["tasks"]
    direct.OUT, direct.RAW = TRAIN, RAW / "training"
    direct.episode(index, 1, graph=offline.PlanGraph(), clock=manifest["clock"])


def run_training(workers):
    prepare()
    manifest = read(TRAIN / "manifest.json")
    pending = [row["index"] for row in manifest["tasks"]
               if not (TRAIN / str(row["index"]) / "broker/1/verified.json").exists()]
    with ThreadPoolExecutor(workers) as pool:
        for future in as_completed(pool.submit(train_job, index) for index in pending):
            print(*future.result(), flush=True)
    return int(any(not (TRAIN / str(row["index"]) / "broker/1/verified.json").exists()
                   for row in manifest["tasks"]))


def train_job(index):
    log = RAW / "training-logs" / f"{index}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as stream:
        code = subprocess.run([sys.executable, "-X", "utf8", __file__, "train", str(index)],
                              cwd=ROOT, stdout=stream, stderr=stream).returncode
    return index, code


def freeze():
    base = read(BASE / "14/training.json")
    runs = [dict(row, repeat=row["source"], passed=True, cost=tuple(row.get("cost", (0, 0, 0))),
                 cases=[offline.Case(c["tool"], c["context"], c["intent"],
                                     tuple((tuple(p), k) for p, k in c["plan"]), c["eligible"])
                        for c in row["cases"]]) for row in base["runs"]]
    manifest = read(TRAIN / "manifest.json")
    by_family = defaultdict(list)
    for row in manifest["tasks"]:
        slot = TRAIN / str(row["index"]) / "broker/1"
        if not (slot / "verified.json").exists() or not read(slot / "result.json")["success"]:
            continue
        run = offline.episode(row, 1, source=TRAIN)
        run["cases"] = [c for c in run["cases"] if c.eligible and all(k == "exact" for _, k in c.plan)]
        if not run["cases"]:
            continue
        run["source"] = run["repeat"] = slot.relative_to(ROOT).as_posix()
        by_family[row["family"]].append(run)
    added = [group[i] for i in range(max(map(len, by_family.values()), default=0))
             for group in by_family.values() if i < len(group)]
    if len(added) < 2:
        raise ValueError("Too few new successful trajectories")
    order = [*base["tasks"], *(run["task"] for run in added)]
    assert len(set(order)) == len(order) and not set(order) & {r["task_id"] for r in direct.tasks()}
    sizes = [14 + len(added)//2, 14 + len(added)]
    from dataclasses import asdict
    for size in sizes:
        graph = offline.PlanGraph()
        graph.learn(added[:size-14])
        snapshot = offline.PlanGraph.from_snapshot(read(BASE / "14/graph.json") + graph.dump())
        selected = runs + added[:size-14]
        arm = OUT / str(size)
        write(arm / "graph.json", snapshot.dump())
        write(arm / "training.json", dict(
            tasks=order[:size], families=sorted({family(task) for task in order[:size]}),
            successful_trajectories=len(selected), plans=len(snapshot.dump()), contexts=len(snapshot.index),
            runs=[dict(task=r["task"], source=r["source"], cases=[asdict(c) for c in r["cases"]])
                  for r in selected]))
        arm_manifest = read(BASE / "14/manifest.json")
        write(arm / "manifest.json", dict(arm_manifest, graph_digest=digest(snapshot.dump()), training_tasks=size))
        write(arm / "rules.json", read(BASE / "14/rules.json"))
    prior = read(BASE / "protocol.json")
    write(OUT / "protocol.json", dict(prior, sizes=sizes, training_order=order,
                                     extra_training_allocated=len(manifest["tasks"]),
                                     extra_training_verified=sum((TRAIN / str(r["index"]) / "broker/1/verified.json").exists()
                                                                 for r in manifest["tasks"])))
    print("test arms", sizes, flush=True)


def test(workers):
    if not (OUT / "protocol.json").exists():
        freeze()
    sizes = read(OUT / "protocol.json")["sizes"]
    jobs = [(size, row["index"]) for row in direct.tasks() for size in sizes]
    with ThreadPoolExecutor(workers) as pool:
        for future in as_completed(pool.submit(test_job, job) for job in jobs):
            print(*future.result(), flush=True)
    return report()


def test_job(job):
    size, index = job
    if (OUT / str(size) / str(index) / "broker/1/verified.json").exists():
        return size, index, 0
    log = RAW / "test-logs" / str(size) / f"{index}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as stream:
        code = subprocess.run([sys.executable, "-X", "utf8", __file__, "test-one", str(size), str(index)],
                              cwd=ROOT, stdout=stream, stderr=stream).returncode
    return size, index, code


def report():
    # Resolve the archived four arms and new arms without writing into the archive.
    curve.OUT = OUT
    rows = curve.summarize()
    combined = read(BASE / "results.json") + rows
    for row in combined:
        root = BASE if row["training_tasks"] <= 14 else OUT
        data = read(root / str(row["training_tasks"]) / "training.json")
        row["training_families"] = len({family(task) for task in data["tasks"]})
        policies = read(root / str(row["training_tasks"]) / "graph.json")
        row["training_tools"] = len({p["tool"] for p in policies})
    write(OUT / "results.json", combined)
    return int(any(r["allocated"] != r["verified"] for r in rows))


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    if mode == "train":
        train(int(args[0]))
    elif mode == "training":
        sys.exit(run_training(int(args[0])))
    elif mode == "test":
        sys.exit(test(int(args[0])))
    elif mode == "test-one":
        curve.OUT = OUT
        curve.episode(*map(int, args))
    elif mode == "report":
        sys.exit(report())
