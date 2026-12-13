
"""AppWorld evaluation of direct delivery with graph routing and LLM fallback."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import subprocess
import sys
from uuid import uuid4

from openai import OpenAI

import common
from common import ROOT, digest, read, write
from b7_accounting import scalars
from field_plan_router import project_fields, propose_fields
import toolsandbox_offline_graph as offline

FORMAL = ROOT / "benchmarks/results/public-formal-60"
NAME = "appworld-graph-rerun-gpt-6-sol-01-direct-fields"
OUT = FORMAL.parent / NAME
RAW = FORMAL.parent / "private" / NAME
MODEL = "gpt-6-sol"
ROUNDS = (1, 2, 3)
offline.VOCAB.update("""
amazon gmail phone spotify venmo splitwise shopping order orders payment balance bill
playlist playlists songs albums contacts account files drive email emails unread read
share shared search list favorite send transfer note notes event events calendar
""".split())


def provider():
    endpoint = read(FORMAL.parent / "common-nine-comparison-01" / MODEL / "manifest.json")["url"]
    return OpenAI(api_key=os.environ["GPT_API"].strip(), base_url=endpoint, timeout=110, max_retries=3)


def tasks(source=OUT):
    return [row for row in read(source / "manifest.json")["tasks"] if row["benchmark"] == "AppWorld"]


def slot(index, repeat):
    return OUT / str(index) / "broker" / str(repeat) / "result.json"


def configure():
    import compare_run
    common.MODEL = compare_run.MODEL = MODEL


def prepare():
    manifest = read(FORMAL / "manifest.json")
    if len(tasks(FORMAL)) != 20:
        raise ValueError("Expected 20 frozen AppWorld tasks")
    write(OUT / "manifest.json", dict(
        manifest, model=MODEL, field_selection_model=MODEL, similarity_model=MODEL,
        source_manifest_digest=digest(manifest), direct_field_delivery=True,
        plan_sources="verified successes from completed earlier rounds; empty initial graph",
        documentation_responses="complete API documentation",
        backup_field_options="function-v3", semantic_judge=True, sandbox_agent=None))
    write(OUT / "rules.json", read(FORMAL / "rules.json"))


def append(path, value):
    with path.open("a", encoding="utf8") as stream:
        print(json.dumps(value, ensure_ascii=False), file=stream)


def graph_for(repeat):
    graph = offline.PlanGraph()
    graph.learn(offline.episode(row, n, source=OUT) for row in tasks() for n in range(1, repeat)
                if slot(row["index"], n).exists() and read(slot(row["index"], n))["success"]
                and slot(row["index"], n).with_name("verified.json").is_file())
    return graph


class DirectEpisode:
    def __init__(self, row, repeat, graph):
        self.row = row
        self.repeat = repeat
        self.graph = graph
        self.frames = {}
        self.schemas = {}
        self.prefix = RAW / "prefix" / str(row["index"]) / str(repeat)
        self.prefix_recorded = False

    def __call__(self, api, folder, role, messages, tools):
        self.schemas.update({tool["function"]["name"]: tool["function"] for tool in tools})
        calls = {action["id"]: action["function"] for m in messages for action in m.get("tool_calls", [])}
        if not self.prefix_recorded and any(m["role"] == "tool" for m in messages):
            self.save_prefix(folder, messages, tools)
        instruction = next(m["content"] for m in messages if m["role"] == "user")
        outgoing, previous = [], ""
        for message in messages:
            if message["role"] != "tool":
                outgoing.append(message)
                continue
            uid = message["tool_call_id"]
            action = calls[uid]
            name = action["name"]
            if uid not in self.frames:
                raw = json.loads(message["content"])
                if name.startswith("api_docs__"):
                    frame = {"payload": raw, "catalog": [],
                             "fields": [dict(kind="EXACT", value=value) for _, value in scalars(raw)]}
                else:
                    options = {path: tuple("*" if isinstance(k, int) else k for k in path)
                               for path, _ in scalars(raw, include_empty=True)}
                    allowed, route = propose_fields(
                        self.graph, instruction, name, raw, self.schemas[name],
                        json.loads(action["arguments"]), previous, sorted(set(options.values())),
                        api, folder, common.completion, semantic_judge=True, option_format="function-v3")
                    selected = {path: value for path, value in scalars(raw, include_empty=True)
                                if options[path] in allowed}
                    frame = dict(payload=project_fields(raw, selected), catalog=[],
                                 fields=[dict(kind="EXACT", value=value) for value in selected.values()])
                    append(folder / "routes.jsonl", dict(call_id=uid, **route))
                self.frames[uid] = frame
                append(folder / "decisions.jsonl", dict(call_id=uid, tool=name, raw=raw, frame=frame, denial=None))
            frame = self.frames[uid]
            output = json.dumps({key: frame[key] for key in ("payload", "catalog")}, ensure_ascii=False)
            outgoing.append(dict(message, content=output))
            previous = name
        return common.completion(api, folder, role, outgoing, tools)

    def save_prefix(self, folder, messages=None, tools=None):
        self.prefix.mkdir(parents=True, exist_ok=True)
        recorded = folder / "model_calls.jsonl"
        lines = recorded.read_text(encoding="utf8") if recorded.exists() else ""
        (self.prefix / "model_calls.jsonl").write_text(lines, encoding="utf8")
        write(self.prefix / "checkpoint.json", dict(
            task_id=self.row["task_id"], benchmark="AppWorld", repeat=self.repeat, model=MODEL,
            initial_sha256=self.row["initial_sha256"], model_calls=len(lines.splitlines()),
            first_tool_input_digest=digest(["agent", messages, tools]) if messages is not None else None,
            terminal_without_tool_input=messages is None))
        self.prefix_recorded = True


def episode(index, repeat):
    from compare_run import run_aw
    configure()
    row = read(OUT / "manifest.json")["tasks"][index]
    if row["benchmark"] != "AppWorld":
        raise ValueError("Expected an AppWorld task")
    path = slot(index, repeat)
    if path.exists():
        return
    folder = RAW / str(index) / str(repeat) / uuid4().hex[:8]
    folder.mkdir(parents=True)
    hook = DirectEpisode(row, repeat, graph_for(repeat))
    success, evaluation = run_aw(row, folder, provider(), hook)
    if not hook.prefix_recorded:
        hook.save_prefix(folder)
    write(path, dict(task_id=row["task_id"], benchmark="AppWorld", initial_sha256=row["initial_sha256"],
                     model=MODEL, repeat=repeat, method="broker", status="evaluated", success=bool(success),
                     evaluation=evaluation, raw_directory=folder.relative_to(ROOT).as_posix(),
                     prefix_directory=hook.prefix.relative_to(ROOT).as_posix(), denial=None,
                     recovery_requests=0, trials={"EXPLORATION": 0, "CONFIRMATION": 0}))
    verify(index, repeat)


def verify(index, repeat):
    import b7_accounting
    import compare_summary
    row = read(OUT / "manifest.json")["tasks"][index]
    path = slot(index, repeat)
    record = read(path)
    stamp = path.with_name("verified.json")
    if stamp.exists() and read(stamp)["result_digest"] == digest(record):
        return
    compare_summary.OUT = b7_accounting.OUT = OUT
    if compare_summary.recheck(row, record) != record["success"]:
        raise ValueError(f"Official recheck disagrees for {index}/{repeat}")
    counts = b7_accounting.inspect(record, index=index)
    write(stamp, dict(result_digest=digest(record), success=record["success"], **counts))


def report():
    from formal_audit import charges
    results, routes = [], Counter()
    for row in tasks():
        attempts = []
        for repeat in ROUNDS:
            path = slot(row["index"], repeat)
            stamp = path.with_name("verified.json")
            if not stamp.exists():
                continue
            run, checked = read(path), read(stamp)
            if checked["result_digest"] != digest(run):
                raise ValueError("Stale AppWorld verification")
            attempts.append(dict(checked, repeat=repeat, recovery_requests=0))
            folder = ROOT / run["raw_directory"]
            for route in offline.records(folder / "routes.jsonl"):
                routes[route["reason"]] += 1
                routes["invalid_field_selection"] += int(route["invalid_backup"])
            for role in ("backup", "judge"):
                routes[role + "_calls"] += len(offline.records(folder / role / "model_calls.jsonl"))
        first_pass = next((i for i, result in enumerate(attempts, 1) if result["success"]), len(attempts))
        results.append(dict(task_id=row["task_id"], attempts=attempts,
                            until_first_success=charges(attempts[:first_pass]) if len(attempts) == 3 else None))
    verified = sum(len(task["attempts"]) for task in results)
    write(OUT / "results.json", dict(
        allocated=60, verified=verified, complete=verified == 60, tasks=results, routes=routes,
        tasks_with_official_pass=sum(any(a["success"] for a in task["attempts"]) for task in results),
        successful_rounds=sum(a["success"] for task in results for a in task["attempts"])))


def launch(index, repeat):
    log = RAW / "logs" / f"{index}-{repeat}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    action = "verify" if slot(index, repeat).exists() else "episode"
    with log.open("ab") as stream:
        return subprocess.run([sys.executable, "-X", "utf8", __file__, action, str(index), str(repeat)],
                              cwd=ROOT, stdout=stream, stderr=stream).returncode


def batch(workers):
    for repeat in ROUNDS:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = {pool.submit(launch, row["index"], repeat): row["index"] for row in tasks()
                    if not slot(row["index"], repeat).with_name("verified.json").exists()}
            errors = []
            for job in as_completed(jobs):
                code = job.result()
                print(jobs[job], repeat, code, flush=True)
                if code:
                    errors.append(jobs[job])
            report()
            if errors:
                raise RuntimeError(f"Incomplete AppWorld round {repeat}: {errors}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "episode", "verify", "batch", "report"))
    parser.add_argument("index", nargs="?", type=int)
    parser.add_argument("repeat", nargs="?", type=int, choices=ROUNDS)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    elif args.action == "batch":
        batch(args.workers)
    elif args.action == "report":
        report()
    else:
        globals()[args.action](args.index, args.repeat)

