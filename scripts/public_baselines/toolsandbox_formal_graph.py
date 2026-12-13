"""Prospective ToolSandbox screening and paired graph-policy experiment."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import re
import subprocess
import sys
import time
import random
from unittest.mock import patch

from common import MODEL, ROOT, digest, read, write
import toolsandbox_transfer as transfer


BASE = transfer.FORMAL.parent / "ts-formal-graph-20"
PRIVATE = transfer.FORMAL.parent / "private/tfg20"
SEED = transfer.FORMAL.parent / "ts-semantic-expansion-01/seed-graph.json"
REPEATS = (1, 2, 3)
ARMS = ("selector", "lookup", "judge")


def retry_transport():
    """Retry the exact provider request inside its still-live native episode."""
    import common
    import compare_run
    from openai import APIConnectionError, APIStatusError
    original = common.completion

    def request(*args, **kwargs):
        for attempt in range(10):
            try:
                return original(*args, **kwargs)
            except (APIConnectionError, APIStatusError) as exc:
                status = getattr(exc, "status_code", None)
                if attempt == 9 or (status is not None and status not in (408,409,429) and status < 500):
                    raise
                time.sleep(min(60, 3 * 2**attempt) + random.random())
    common.completion = compare_run.completion = request


def family(name):
    return re.sub(r"_(?:multiple_user_turn|implicit|alt)(?=_|$)", "", name)


def freeze():
    import toolsandbox_run as ts
    from toolsandbox_clock import install
    if (BASE / "manifest.json").exists():
        return
    seed = read(SEED)
    known = {task.split("::")[-1] for p in seed["policies"] for task, _ in p["sources"]}
    excluded = set(known)
    for path in [transfer.FORMAL / "manifest.json", *transfer.FORMAL.parent.glob("ts-*/manifest.json")]:
        excluded.update(t["task_id"] for t in read(path)["tasks"] if t["benchmark"] == "ToolSandbox")
    clock = int(time.time())
    install(clock)
    scenarios = {}
    factories = (ts.named_multiple_tool_call_scenarios, ts.named_multiple_user_turn_scenarios,
                 ts.named_single_tool_call_scenarios, ts.named_insufficient_information_scenarios)
    remote = {"search_lat_lon", "search_location_around_lat_lon", "search_weather_around_lat_lon",
              "search_stock", "convert_currency"}
    for factory in factories:
        for name, scenario in factory(ts.ToolBackend.DEFAULT).items():
            if name in excluded:
                continue
            if remote.intersection(scenario.starting_context.tool_allow_list or []):
                continue
            scenarios[name] = (factory.__name__, scenario)
    # Interleave task families, then official variants within a family.
    families = {}
    for name in sorted(scenarios, key=lambda n: digest(["tfg20", n])):
        families.setdefault(family(name), []).append(name)
    names = [variants[k] for k in range(max(map(len, families.values())))
             for variants in families.values() if k < len(variants)]
    rules = read(transfer.FORMAL / "rules.json")
    tasks = []
    for index, name in enumerate(names):
        factory, scenario = scenarios[name]
        state = scenario.starting_context.to_dict(serialize_console=False)
        path = PRIVATE / "initial" / f"{index}.json"
        write(path, state)
        tasks.append(dict(index=index, benchmark="ToolSandbox", task_id=name, factory=factory,
                          family=family(name), group="pooled",
                          stratum="rewrite" if family(name) in {family(t) for t in known} else "new_goal",
                          initial_sha256=digest(state), paths={"initial":path.relative_to(ROOT).as_posix()}))
    spec = dict(model=MODEL, clock=clock, repeats=3, target=20, tasks=tasks,
                excluded_task_ids=sorted(excluded), no_remote_tools=sorted(remote),
                seed_digest=digest(seed), threshold=0.90, preserve_literal_keys=True,
                backup_field_options="function-v3", rules_sha256=digest(rules),
                boundary_sha256=hashlib.sha256(Path(transfer.__file__).with_name("public_controls.py").read_bytes()).hexdigest())
    write(BASE / "full/rules.json", rules)
    write(BASE / "full/manifest.json", spec)
    write(BASE / "manifest.json", spec)


def full(index, rep):
    import toolsandbox_run as ts
    retry_transport()
    row = read(BASE / "manifest.json")["tasks"][index]
    if not row.get("distractions"):
        ts.TASKS[row["task_id"]] = getattr(ts, row["factory"])
    transfer.OUT, transfer.RAW = BASE, PRIVATE
    transfer.one("full", index, rep)


def call(mode, index, rep):
    log = PRIVATE / "logs" / f"{mode}-{index}-{rep}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf8") as stream:
        subprocess.run([sys.executable, __file__, mode, str(index), str(rep)], stdout=stream,
                       stderr=subprocess.STDOUT, check=True)


def screen():
    freeze()
    spec = read(BASE / "manifest.json")
    picked = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for row in spec["tasks"]:
            index = row["index"]
            jobs = [pool.submit(call, "full", index, rep) for rep in REPEATS
                    if not (BASE / "full" / str(index) / "full" / str(rep) / "verified.json").exists()]
            for job in jobs:
                job.result()
            scores = []
            for rep in REPEATS:
                slot = BASE / "full" / str(index) / "full" / str(rep)
                v, r = read(slot / "verified.json"), read(slot / "result.json")
                assert v["result_digest"] == digest(r) and r["initial_sha256"] == row["initial_sha256"]
                scores.append(v["score"])
            if 1 in scores:
                picked.append(index)
            write(BASE / "screen-progress.json", dict(completed_tasks=index+1, qualified=picked))
            if len(picked) == spec["target"]:
                write(BASE / "cohort.json", dict(candidate_manifest_digest=digest(spec), indices=picked))
                return
    raise RuntimeError("Candidate pool exhausted")


def normalize(instruction):
    match = re.fullmatch(r"(?:please\s+)?(?:get rid of|delete|cancel|remove)\s+((?:my|the) (?:next|upcoming) reminder)[.!]?",
                         instruction.strip(), re.IGNORECASE)
    return f"Remove {match[1].lower()}." if match else instruction


def bind(path, value):
    if path.exists():
        if read(path) != value:
            raise ValueError(f"Frozen inputs changed at {path}")
    else:
        write(path, value)


def reserve():
    """Freeze extra official scenario IDs without changing the original candidate order."""
    import random
    import tool_sandbox.scenarios as upstream
    import toolsandbox_run as ts
    from toolsandbox_clock import install
    original = read(BASE / "manifest.json")
    if (BASE / "reserve.json").exists():
        return
    bind(BASE / "initial-manifest.json", original)
    install(original["clock"])
    random.seed(20261202)
    known = {s[0].split("::")[-1] for p in read(SEED)["policies"] for s in p["sources"]}
    past = {family(name) for name in known}
    rows = []
    factories = [ts.named_multiple_tool_call_scenarios, ts.named_multiple_user_turn_scenarios,
                 ts.named_single_tool_call_scenarios, ts.named_insufficient_information_scenarios]
    # Run upstream's own augmentation loop one base scenario at a time to bound memory.
    for factory in factories:
        for name, base in factory(ts.ToolBackend.DEFAULT).items():
            remote = set(original["no_remote_tools"])
            if remote.intersection(base.starting_context.tool_allow_list or []):
                continue
            with ExitStack() as stack:
                for f in factories:
                    stack.enter_context(patch.object(upstream, f.__name__, return_value={name:base} if f==factory else {}))
                augmented = upstream.named_scenarios(ts.ToolBackend.DEFAULT)
            for count in (3,10):
                task = f"{name}_{count}_distraction_tools"
                ctx = augmented[task].starting_context
                if remote.intersection(ctx.tool_allow_list or []):
                    continue
                path = PRIVATE / "extra" / f"{len(rows)}.json"
                state = ctx.to_dict(serialize_console=False)
                write(path, state)
                rows.append(dict(benchmark="ToolSandbox", task_id=task, base_task=name, family=family(name),
                            factory="augmented_scenario", group="pooled", distractions=count,
                            stratum="tool_variant_seen_base" if name in original["excluded_task_ids"] else
                                    ("rewrite" if family(name) in past else "new_goal"),
                            initial_sha256=digest(state), paths={"initial":path.relative_to(ROOT).as_posix()}))
    # Give each familiar and each new business family a first turn before its other variants.
    families = {}
    for row in sorted(rows, key=lambda r: (r["distractions"], digest(["reserve", r["task_id"]]))):
        families.setdefault(row["family"], []).append(row)
    ordered = [items[k] for k in range(max(map(len, families.values()))) for items in families.values() if k<len(items)]
    for index, row in enumerate(ordered, len(original["tasks"])):
        row["index"] = index
    write(BASE / "reserve.json", dict(original_digest=digest(original), tasks=ordered))


def activate_reserve():
    original = read(BASE / "initial-manifest.json")
    extra = read(BASE / "reserve.json")
    assert digest(original) == extra["original_digest"]
    merged = dict(original, tasks=original["tasks"] + extra["tasks"])
    for path in (BASE / "full/manifest.json", BASE / "manifest.json"):
        if read(path) not in (original, merged):
            raise ValueError("Unexpected candidate manifest")
        write(path, merged)


def setup():
    spec = read(BASE / "manifest.json")
    cohort = read(BASE / "cohort.json")
    indices = cohort["indices"]
    assert cohort["candidate_manifest_digest"] == digest(spec)
    assert len(indices) == len(set(indices)) == spec["target"]
    seed = read(SEED)
    rules = read(BASE / "full/rules.json")
    assert spec["seed_digest"] == digest(seed) and spec["rules_sha256"] == digest(rules)
    for arm in ARMS:
        study = BASE / arm
        rows = []
        for index, candidate in enumerate(indices):
            row = dict(spec["tasks"][candidate], index=index, candidate_index=candidate)
            rows.append(row)
            for rep in REPEATS:
                src = BASE / "full" / str(candidate) / "full" / str(rep)
                dest = study / "full" / str(index) / "full" / str(rep)
                for name in ("result.json", "verified.json"):
                    bind(dest / name, read(src / name))
        config = dict(spec, tasks=rows, arm=arm, semantic_judge=arm=="judge",
                      ordering="repeat then cohort index; learning pooled across strata")
        for path in (study, study / "graph"):
            bind(path / "manifest.json", config)
        bind(study / "seed-graph.json", seed)
        bind(study / "graph/rules.json", rules)


def broker(arm, index, rep):
    from native_b7 import PublicEngine
    import toolsandbox_offline_graph as offline
    import toolsandbox_run as ts
    retry_transport()
    row = read(BASE / arm / "manifest.json")["tasks"][index]
    if not row.get("distractions"):
        ts.TASKS[row["task_id"]] = getattr(ts, row["factory"])
    transfer.OUT, transfer.RAW = BASE / arm, PRIVATE / arm
    protect, make_case = PublicEngine.protect, offline.example

    def shared_protect(engine, native, *args):
        return protect(engine, dict(native, instruction=normalize(native["instruction"])), *args)

    def shared_case(decision, delivery, instruction, *args):
        return make_case(decision, delivery, normalize(instruction), *args)

    with ExitStack() as stack:
        stack.enter_context(patch.object(PublicEngine, "protect", shared_protect))
        stack.enter_context(patch.object(offline, "example", shared_case))
        if arm == "selector":
            stack.enter_context(patch.object(transfer, "learned_graph", lambda row, rep: offline.PlanGraph()))
        transfer.one("graph", index, rep)
        if arm != "selector":
            after = transfer.learned_graph(dict(row, index=index+1), rep).dump()
            write(transfer.OUT / "graph" / str(index) / "broker" / str(rep) / "graph-after.json",
                  dict(policy_count=len(after), digest=digest(after), task=row["task_id"], repeat=rep))
            if index+1 == len(read(transfer.OUT / "manifest.json")["tasks"]) and rep == REPEATS[-1]:
                write(transfer.OUT / "updated-graph.json", dict(read(SEED), policies=after))


def run_arm(arm):
    rows = read(BASE / arm / "manifest.json")["tasks"]
    for rep in REPEATS:
        for row in rows:
            index = row["index"]
            slot = BASE / arm / "graph" / str(index) / "broker" / str(rep)
            if (slot / "verified.json").exists() and (arm == "selector" or (slot / "graph-after.json").exists()):
                if read(slot / "verified.json")["result_digest"] != digest(read(slot / "result.json")):
                    raise ValueError("Checkpoint result changed")
                continue
            call(arm, index, rep)


def compare():
    setup()
    with ThreadPoolExecutor(max_workers=len(ARMS)) as pool:
        list(pool.map(run_arm, ARMS))
    from toolsandbox_formal_graph_report import summarize
    summarize()


if __name__ == "__main__":
    if sys.argv[1] == "screen":
        screen()
    elif sys.argv[1] == "full":
        full(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1] == "compare":
        compare()
    elif sys.argv[1] == "reserve":
        reserve()
    elif sys.argv[1] == "continue":
        if not (BASE / "cohort.json").exists():
            activate_reserve()
            screen()
        compare()
    elif sys.argv[1] in ARMS:
        broker(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
