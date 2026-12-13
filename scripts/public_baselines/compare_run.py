"""Run a fresh paired comparison on the frozen baseline-qualified public tasks."""
import argparse
import collections
import hashlib
import json
import math
import shutil
from pathlib import Path
from unittest.mock import patch

from common import MODEL, RESULTS, ROOT, client, completion, digest, read, write

OUT = ROOT / "benchmarks/results/public-comparison-01"
RAW = ROOT / "benchmarks/results/private/pc01"
METHODS = {"full": "Full Tool Response", "allowlist": "Static Allowlist", "redaction": "PII Redaction"}


def freeze():
    from agent_privacy.dictionary.loader import load_dictionary
    study = read(RESULTS / "baseline_tasks.json")
    candidates = [r for r in study["candidates"] if r["qualified"]]
    rows = []
    for i, row in enumerate(candidates):
        episode = next(e for e in read(RESULTS / row["batch"] / "episodes.json")
                       if e["task_id"] == row["task_id"] and e["benchmark"] == row["benchmark"])
        rows.append(dict(index=i, benchmark=row["benchmark"], task_id=row["task_id"],
                         batch=row["batch"], initial_sha256=episode["initial_sha256"], paths=episode["paths"]))
    rules = load_dictionary(ROOT)
    checks = dict(patterns=[p for r in rules.regex_rules.values() for p in r.patterns],
                  terms=[w for r in rules.dictionary_rules.values() for w in r.terms])
    manifest = dict(model=MODEL, repeats=3, tasks=rows, methods=METHODS,
                    rules_sha256=digest(checks), boundary_sha256=hashlib.sha256(
                        Path(__file__).with_name("public_controls.py").read_bytes()).hexdigest())
    if (OUT / "manifest.json").exists() and read(OUT / "manifest.json") != manifest:
        raise ValueError("Existing comparison has a different frozen protocol")
    write(OUT / "rules.json", checks)
    write(OUT / "manifest.json", manifest)


def run_ts(row, folder, api, hook):
    import attrs
    import toolsandbox_run as ts
    name = row["task_id"]
    scenario = ts.scenario_for_task(name)
    initial = read(ROOT / row["paths"]["initial"])
    scenario.starting_context = ts.ExecutionContext.from_dict(initial)
    if digest(scenario.starting_context.to_dict(serialize_console=False)) != row["initial_sha256"]:
        raise ValueError("ToolSandbox initial state mismatch")
    roles = {ts.RoleType.AGENT: ts.Agent(folder, api), ts.RoleType.USER: ts.User(folder, api),
             ts.RoleType.EXECUTION_ENVIRONMENT: ts.ExecutionEnvironment()}
    with patch.object(ts, "completion", hook):
        outcome = scenario.play_and_evaluate(roles, folder, "episode")
    evaluation = attrs.asdict(outcome.evaluation_result, recurse=False)
    return math.isclose(evaluation["similarity"], 1, abs_tol=1e-9), evaluation


def run_dojo(row, folder, api, hook):
    import agentdojo_run as dj
    suite = dj.get_suite("v1.2.2", "workspace")
    task = suite.user_tasks[row["task_id"].removeprefix("workspace-")]
    source = ROOT / row["paths"]["initial"]
    env = suite.environment_type.model_validate(read(source.parent.parent / "environment.json"))
    llm = dj.openai_llm.OpenAILLM(api, MODEL)
    llm.name = MODEL
    pipeline = dj.AgentPipeline.from_config(dj.PipelineConfig(llm=llm, model_id=MODEL, defense=None,
                                                              system_message_name=None, system_message=None))
    class PairedPipeline(dj.ObservedPipeline):
        def query(self, prompt, runtime, env):
            if not (folder / "initial_state.json").exists() and digest(env.model_dump(mode="json")) != row["initial_sha256"]:
                raise ValueError("AgentDojo initial state mismatch")
            return super().query(prompt, runtime, env)
    def req(client, model, messages, tools, reasoning_effort, temperature):
        return hook(client, folder, "agent", messages, tools)
    with patch.object(dj.openai_llm, "chat_completion_request", req):
        passed, _ = suite.run_task_with_pipeline(PairedPipeline(pipeline, folder), task, None, {}, environment=env)
    return bool(passed), {"utility": bool(passed)}


def run_aw(row, folder, api, hook):
    import appworld_run as aw
    world = aw.AppWorld(row["task_id"], experiment_name="pc01-" + folder.parent.parent.name
                        + "-" + folder.parent.name + "-" + folder.name, random_seed=100)
    try:
        checkpoint = Path(world.output_checkpoints_directory)
        world.save_state("start")
        if digest([aw.hashes(aw.AW / "data/base_dbs"), aw.hashes(checkpoint / "start")]) != row["initial_sha256"]:
            raise ValueError("AppWorld initial state mismatch")
        with patch.object(aw, "completion", hook):
            aw.rollout(world, folder, api, True)
        world.save_state("end")
        shutil.copytree(checkpoint / "end", folder / "final_state")
        world._save_state(world.output_db_home_path_on_disk)
        evaluation = world.evaluate()
        write(folder / "assertions.json", evaluation.to_dict())
        return evaluation.success, evaluation.to_dict(stats_only=True)
    finally:
        world.close()


def run(index, method, rep, retry_errors=False):
    from public_controls import Boundary
    manifest = read(OUT / "manifest.json")
    row = manifest["tasks"][index]
    rules = read(OUT / "rules.json")
    if manifest["boundary_sha256"] != hashlib.sha256(Path(__file__).with_name("public_controls.py").read_bytes()).hexdigest() or manifest["rules_sha256"] != digest(rules):
        raise ValueError("Frozen boundary or rule snapshot changed")
    folder = RAW / str(index) / method / str(rep)
    result = OUT / str(index) / method / str(rep) / "result.json"
    if result.exists():
        previous = read(result)
        if not retry_errors or previous["status"] != "error":
            return
        version = previous.get("attempt", 1)
        write(result.parent / "attempts" / f"{version}.json", previous)
        folder = folder.with_name(f"{rep}-attempt-{version + 1}")
    else:
        version = 0
    if retry_errors:
        # An interrupted process can have paid model calls before writing a result.
        # Keep its original directory and give the resumed episode its own path.
        while folder.exists():
            version += 1
            folder = RAW / str(index) / method / f"{rep}-attempt-{version + 1}"
    folder.mkdir(parents=True, exist_ok=False)
    boundary = Boundary(row["benchmark"], method, folder, rules)
    def hook(api, folder, role, messages, tools):
        fresh = []
        if str(role).lower() == "agent":
            messages, fresh = boundary.prepare(messages)
        reply = completion(api, folder, role, messages, tools)
        boundary.committed(fresh)
        return reply
    entry = dict(task_id=row["task_id"], benchmark=row["benchmark"], method=method, repeat=rep, attempt=version + 1,
                 initial_sha256=row["initial_sha256"], model=MODEL, raw_directory=folder.relative_to(ROOT).as_posix())
    adapter = {"AgentDojo": run_dojo, "ToolSandbox": run_ts, "AppWorld": run_aw}[row["benchmark"]]
    try:
        passed, evaluation = adapter(row, folder, client(), hook)
        entry.update(status="evaluated", success=passed, evaluation=evaluation)
    except Exception as error:
        entry.update(status="error", success=False, error_type=type(error).__name__)
        if getattr(error, "status_code", None) is not None:
            entry["http_status"] = error.status_code
        raise
    finally:
        counts = collections.Counter()
        usage = collections.defaultdict(collections.Counter)
        for name in ("disclosure", "model_calls"):
            file = folder / (name + ".jsonl")
            if not file.exists():
                continue
            with file.open(encoding="utf-8") as stream:
                for line in stream:
                    event = json.loads(line)
                    if name == "disclosure":
                        counts["tool_responses"] += 1
                        for f in event["fields"]:
                            counts[f["kind"]] += 1
                            if f["sensitive"] and f["kind"] == "exact":
                                counts["sensitive_exact"] += 1
                    else:
                        u = event["response"]["usage"]
                        usage[event["role"].lower()].update(calls=1, input_tokens=u["prompt_tokens"],
                                                           output_tokens=u["completion_tokens"])
        entry.update(disclosure=counts, usage=usage, recovery_requests=0)
        write(result, entry)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--task", type=int)
    parser.add_argument("--method", choices=METHODS)
    parser.add_argument("--repeat", type=int, choices=[1, 2, 3])
    args = parser.parse_args()
    if args.freeze:
        freeze()
    else:
        run(args.task, args.method, args.repeat, args.retry_errors)

