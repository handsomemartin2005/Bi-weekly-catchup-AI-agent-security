"""Run a function-calling agent on original AppWorld train tasks and checkpoints."""
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path

from common import MODEL, RESULTS, ROOT, client, completion, digest, read, write

AW = Path(os.environ.get("APPWORLD_ROOT", ROOT / ".uv-cache/public-bench/AppWorld")).resolve()
os.environ["APPWORLD_ROOT"] = str(AW)
from appworld import AppWorld


def hashes(folder):
    values = {}
    for path in sorted(folder.iterdir()):
        if path.is_file():
            with path.open("rb") as stream:
                values[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return values


def documented_tools(name, args, response, docs):
    if name == "api_docs__show_api_descriptions" and isinstance(response, list):
        return docs.get(args.get("app_name"), [])
    if name == "api_docs__show_api_doc":
        response = [response]
    elif name != "api_docs__search_api_docs":
        return []
    found = []
    for item in response if isinstance(response, list) else []:
        app = item.get("app_name")
        api_name = item.get("api_name")
        found.extend(tool for tool in docs.get(app, [])
                     if tool["function"]["name"] == f"{app}__{api_name}")
    return found


def rollout(world, raw, api, cumulative):
    docs = {p.stem: [{"type": "function", "function": item["function"]} for item in read(p)]
            for p in (AW / "data/api_docs/function_calling").glob("*.json")}
    write(raw / "schema.json", docs)
    discovery = ("Use api_docs to discover tools. Listing an app exposes its APIs; "
                 "looking up a specific API or searching the docs exposes the matching APIs. "
                 "Previously discovered tools remain available up to the schema limit. "
                 if cumulative else
                 "Calling api_docs__show_api_descriptions for an app makes its tools available. ")
    messages = [{"role": "system", "content": "Use AppWorld APIs to complete the user's task. "
                 + discovery + "Use supervisor__complete_task when finished."},
                {"role": "user", "content": world.task.instruction}]
    active = None
    core_tools = docs["supervisor"] + docs["api_docs"]
    core_names = {tool["function"]["name"] for tool in core_tools}
    discovered = {}
    for _ in range(45):
        apps = ["supervisor", "api_docs"]
        if active and active not in apps:
            apps.append(active)
        tools = [tool for app in apps for tool in docs[app]]
        if cumulative:
            tools = core_tools + list(discovered.values())
        names = {tool["function"]["name"] for tool in tools}
        reply = completion(api, raw, "agent", messages, tools).choices[0].message
        messages.append(reply.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True))
        for call in reply.tool_calls or []:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments)
                if name not in names:
                    raise ValueError("Unknown tool")
                app, action = name.split("__", 1)
                # Requester reserves transport options that are not tool parameters.
                schema = next(t["function"] for t in tools if t["function"]["name"] == name)
                if set(args) - schema["parameters"].get("properties", {}).keys():
                    raise ValueError("Unknown parameter")
                response = world.requester.request(app, action, raise_on_failure=False, **args)
                if cumulative:
                    for tool in documented_tools(name, args, response, docs):
                        key = tool["function"]["name"]
                        if key not in core_names:
                            discovered.pop(key, None)
                            discovered[key] = tool
                    while len(core_tools) + len(discovered) > 128:
                        del discovered[next(iter(discovered))]
                if name == "api_docs__show_api_descriptions" and args.get("app_name") in docs:
                    active = args["app_name"]
            except (ValueError, TypeError, KeyError) as exc:
                response = {"error": str(exc)}
            messages.append(dict(role="tool", tool_call_id=call.id, content=json.dumps(response)))
            write(raw / "trajectory.json", messages)
        if not reply.tool_calls or world.task_completed():
            break
    write(raw / "trajectory.json", messages)


def run(task, batch, cumulative=False):
    root = RESULTS / batch / "AppWorld" / task
    raw_root = ROOT / "benchmarks/results/private/public-baselines" / batch / "AppWorld" / task
    raw_root.mkdir(parents=True, exist_ok=True)
    api = client()
    bases = hashes(AW / "data/base_dbs")
    for repeat in range(1, 4):
        record = root / str(repeat) / "result.json"
        if record.exists():
            saved = read(record).get("tool_discovery", "single_app")
            if saved != ("cumulative" if cumulative else "single_app"):
                raise ValueError(f"Incompatible discovery setting in {record}")
            continue
        raw = raw_root / str(repeat)
        if raw.exists():
            from uuid import uuid4
            archive = raw_root / f"{repeat}-interrupted-{uuid4().hex[:8]}"
            if raw.resolve().parent != raw_root.resolve() or archive.resolve().parent != raw_root.resolve():
                raise ValueError("Unexpected AppWorld attempt path")
            raw.rename(archive)
        raw.mkdir(exist_ok=False)
        world = AppWorld(task, experiment_name=f"{batch}-baseline-{repeat}", random_seed=100)
        try:
            checkpoint = Path(world.output_checkpoints_directory)
            initial = raw_root / "initial_state"
            if not initial.exists():
                world.save_state("source")
                shutil.copytree(checkpoint / "source", initial)
            # A newly constructed AppWorld has already loaded the official task
            # databases and set the task clock. Verify it against the frozen copy.
            world.save_state("verified")
            signature = hashes(initial)
            if signature != hashes(checkpoint / "verified"):
                raise ValueError("Restored AppWorld database differs from saved state")
            write(raw_root / "base_db_hashes.json", bases)
            result = dict(benchmark="AppWorld", task_id=task, repeat=repeat, model=MODEL,
                          method="Full Tool Response", initial_sha256=digest([bases, signature]))
            result["tool_discovery"] = "cumulative" if cumulative else "single_app"
            rollout(world, raw, api, cumulative)
            world.save_state("final")
            shutil.copytree(checkpoint / "final", raw / "final_state")
            world._save_state(world.output_db_home_path_on_disk)
            evaluation = world.evaluate()
            write(raw / "evaluation.json", evaluation.to_dict())
            result.update(status="evaluated", success=evaluation.success,
                          evaluation=evaluation.to_dict(stats_only=True),
                          raw_directory=raw.relative_to(ROOT).as_posix())
            write(record, result)
        finally:
            world.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task")
    parser.add_argument("--batch", default="pilot-01")
    parser.add_argument("--cumulative", action="store_true")
    args = parser.parse_args()
    run(args.task, args.batch, args.cumulative)

