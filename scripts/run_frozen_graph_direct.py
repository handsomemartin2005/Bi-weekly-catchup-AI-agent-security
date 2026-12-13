"""Evaluate direct field selection on the frozen synthetic study fixtures."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import os
import shutil
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/public_baselines")]

from openai import OpenAI, APIError
from common import read, write
from field_plan_router import propose_fields
from toolsandbox_offline_graph import PlanGraph, VOCAB, example, records
from agent_privacy.experiments.controls import StudyControl
from agent_privacy.experiments.dataset import read_dataset
from agent_privacy.workflow.kernel import schema_catalog
from scripts import run_vendor_counts as vendor_counts
from scripts.qualify_expanded_benchmark import TRANSIENT


BENCH = ROOT / "benchmarks/common-nine-expanded"
HISTORY = ROOT / "benchmarks/results/common-nine-comparison-01"
OUT = HISTORY.parent / "common-nine-graph-direct-01"
HISTORY_MODELS = read(BENCH / "models.json")
GEMINI_ORIGINAL = "gemini-3.5-flash"
GEMINI_FOLLOWUP = "gemini-3.8-flash"
GEMINI_SCHEMA = "direct-original-values-v1"
MODELS = [GEMINI_FOLLOWUP if m == GEMINI_ORIGINAL else m for m in HISTORY_MODELS]
SCHEMAS = schema_catalog()
CASE_LIST = read_dataset(BENCH / "benchmark.jsonl")
CASES = {case.case_id: case for case in CASE_LIST}
VOCAB.update("""
refund order paid currency status delivery reply recipient subject attachment title event timezone
address latitude longitude coordinate route sku unchanged pass field verify completion correct read
booking destination amount plan original order event reply text
""".split())


def field_paths(schema, path=()):
    if schema.get("x-canonical-name"):
        yield schema["x-canonical-name"], path
    for name, spec in schema.get("properties", {}).items():
        yield from field_paths(spec, (*path, name))
    if "items" in schema:
        yield from field_paths(schema["items"], (*path, "*"))


def goal(task):
    return task.get("user_instruction") or task["user_goal"]


def schema_for(tool):
    return dict(SCHEMAS[tool], description=f"Read or operate on the synthetic {tool} record.")


def signature(options):
    # The paths, along with the tool schema and previous tool, describe the result structure.
    return {"/".join(path): None for path in options}


def archived_runs():
    for model in HISTORY_MODELS:
        folder = HISTORY / model
        original = records(folder / "episodes.jsonl")
        retry = {(row["case"], row["method"]): row for row in records(folder / "transport-retry.jsonl")}
        effective = [retry.get((row["case"], row["method"]), row) for row in original]
        full = {row["case"]: row for row in effective if row["method"] == "B0"}
        for row in effective:
            if row["method"] != "B7" or not row["success"]:
                continue
            case = CASES[row["case"]]
            by_ordinal = {frame["ordinal"]: frame for frame in full[case.case_id]["frames"]}
            frequencies = Counter(frame["ordinal"] for frame in row["frames"])
            examples = []
            for frame in row["frames"]:
                ordinal, tool = frame["ordinal"], frame["tool"]
                source = by_ordinal.get(ordinal)
                if frequencies[ordinal] != 1 or not source or source["tool"] != tool:
                    continue
                if any(f["kind"] != "EXACT" for f in frame["fields"]):
                    continue
                if any(f["kind"] != "EXACT" for f in source["fields"]):
                    continue
                bindings = {}
                for role, path in field_paths(SCHEMAS[tool]["output"]):
                    bindings.setdefault(role, []).append(path)
                available = {f["role"] for f in source["fields"]}
                chosen = {f["role"] for f in frame["fields"]}
                if not chosen <= available or any(len(bindings.get(role, [])) != 1 for role in available):
                    continue
                source_counts = Counter(f["role"] for f in source["fields"])
                picked_counts = Counter(f["role"] for f in frame["fields"])
                if any(picked_counts[role] != source_counts[role] for role in chosen):
                    continue
                options = {bindings[role][0] for role in available}
                delivered = {bindings[role][0] for role in chosen}
                prev = case.task["steps"][ordinal - 1]["tool"] if ordinal else ""
                examples.append(example(
                    {"tool": tool, "raw": signature(options), "frame": {}},
                    {"fields": [{"raw_path": p, "kind": "exact"} for p in delivered],
                     "withheld_paths": options - delivered},
                    goal(case.task), schema_for(tool), {}, prev))
            if examples:
                yield dict(task=case.case_id, repeat=model, passed=True,
                           cost=(row["sensitive_plaintext"], row["total_count"], 0), cases=examples)


def config(model):
    source = GEMINI_ORIGINAL if model == GEMINI_FOLLOWUP else model
    manifest = read(HISTORY / source / "manifest.json")
    url = manifest["url"]
    if model in {"gpt-6.1-terra", "gpt-6-luna"}:
        url = read(HISTORY / "gpt-6-sol" / "manifest.json")["url"]
    key = ("GPT_API" if model.startswith("gpt-") else "GLM_API" if model.startswith("glm-")
           else "DEEPSEEK_API" if model.startswith("deepseek-") else "GEMINI_API")
    return SimpleNamespace(model=model, vendor=manifest["vendor"], url=url,
                           key_name=key, max_tokens=1024)


def api_for(settings, *, retries=2, timeout=45):
    if settings.model == "deepseek-v4-pro" and retries:
        retries = max(retries, 10)
    return OpenAI(api_key=os.environ[settings.key_name].strip(), base_url=settings.url,
                  timeout=timeout, max_retries=retries)


class RelayGateway(vendor_counts.CompatibleGateway):
    """Preserve the native request/response format with per-request transport retries."""
    def __init__(self, settings):
        super().__init__(settings.url, settings.key_name)
        self.api = api_for(settings, retries=3, timeout=120)

    def submit(self, body, timeout):
        if body["model"] == GEMINI_FOLLOWUP:
            # DirectControl emits exact values only. The shared tool catalog also
            # advertises opaque handles for other study modes.
            for tool in body["tools"]:
                properties = tool["function"]["parameters"].get("properties", {})
                for name, definition in list(properties.items()):
                    choices = definition.get("anyOf", [])
                    if (len(choices) == 2 and choices[1].get("properties") ==
                            {"handle": {"type": "string"}} and choices[1].get("required") == ["handle"]):
                        properties[name] = choices[0]
        if body["model"].startswith("deepseek-"):
            body["thinking"] = {"type": "disabled"}
        return self.api.post("/chat/completions", body=body, cast_to=object)


def probe(model):
    settings = config(model)
    if not os.environ.get(settings.key_name, "").strip():
        return dict(ready=False, error="missing_credential")
    try:
        api = api_for(settings, retries=0, timeout=22)
        reply = api.chat.completions.create(
            model=model, messages=[{"role": "user", "content": "Reply OK."}], max_tokens=64)
        return dict(ready=reply.model == model, returned_model=reply.model)
    except APIError as exc:
        return dict(ready=False, error=type(exc).__name__, status=getattr(exc, "status_code", None))


def chooser(model):
    def complete(api, folder, role, messages, tools=None, *, tool_choice=None):
        params = dict(model=model, messages=messages, max_tokens=1024, temperature=0)
        if model == "glm-5.3":
            params["extra_body"] = {"reasoning_effort": "low"}
        if model.startswith("deepseek"):
            params["extra_body"] = {"thinking": {"type": "disabled"}}
        if tools is not None:
            params["tools"] = tools
        if tool_choice is not None:
            params["tool_choice"] = tool_choice
        reply = api.chat.completions.create(**params)
        if reply.model != model:
            raise ValueError(f"Unexpected selector model {reply.model}")
        return reply

    return complete


class DirectControl(StudyControl):
    def select(self, captured, task):
        tool = captured.normalized.envelope.tool_name
        fields = captured.normalized.field_registry.fields
        schema_paths = {role: path for role, path in field_paths(SCHEMAS[tool]["output"])}
        paths = {str(field.field_id): schema_paths[captured.contract.canonical_names[field.field_id]]
                 for field in fields}
        options = sorted(set(paths.values()))
        allowed, route = propose_fields(
            self.graph, goal(task), tool, signature(options), schema_for(tool), {}, self.previous, options,
            self.api, self.folder, self.complete, semantic_judge=True, option_format="function-v3")
        self.previous = tool
        self.routes.append(route)
        return {fid: "EXACT" if path in allowed else "WITHHELD" for fid, path in paths.items()}

    def frame(self, captured, task, kinds, token):
        frame, source, measured = super().frame(captured, task, kinds, token)
        frame.update(catalog=[], continuation_token=None)
        return frame, source, measured


def run_one(model, index, seed_runs, expected_fixtures):
    case = CASE_LIST[index]
    path = OUT / model / f"{index:02}.json"
    if path.exists():
        previous = read(path)
        if model == GEMINI_FOLLOWUP and previous.get("tool_schema_revision") != GEMINI_SCHEMA:
            archive = OUT / "before-gemini-schema-fix" / model / path.name
            archive.parent.mkdir(parents=True, exist_ok=True)
            if not archive.exists():
                shutil.copy2(path, archive)
        elif previous["status"] == "evaluated":
            return
    settings = config(model)
    graph = PlanGraph()
    graph.learn(run for run in seed_runs if run["task"] != case.case_id)
    raw = OUT.parent / "private" / OUT.name / model / f"{index:02}"
    if model == GEMINI_FOLLOWUP:
        raw = raw / GEMINI_SCHEMA
    raw.mkdir(parents=True, exist_ok=True)
    secret = hashlib.sha256(b"synthetic paired vendor counts fixture v1").digest()
    routes = []

    class ConfiguredControl(DirectControl):
        def __init__(self, root, method, **kwargs):
            super().__init__(root, "B1", **kwargs)
            self.graph, self.api, self.folder = graph, api_for(settings, retries=3, timeout=120), raw
            self.previous, self.routes, self.complete = "", routes, chooser(model)

    try:
        # The native runner handles the original agent budget, oracle and disclosure counts.
        provider = RelayGateway(settings)
        try:
            row = vendor_counts.execute(ROOT, case, "graph_direct", settings, secret,
                                       control=ConfiguredControl, provider=provider)
        finally:
            provider.api.close()
        if row["effective_input"] != expected_fixtures[case.case_id]:
            raise ValueError("Frozen fixture mismatch")
        if row["model_ids"] not in ([], [model]) or row["actual_m9_trials"] or row["recovery_requests"]:
            raise ValueError("Unexpected agent model or sandbox/recovery execution")
        status = "infrastructure_error" if row["error"] in TRANSIENT | {"RemoteDisconnected"} else "evaluated"
        write(path, dict(row, model=model, endpoint=settings.url, status=status, routes=routes,
                         tool_schema_revision=GEMINI_SCHEMA if model == GEMINI_FOLLOWUP else "original"))
        print(model, index, status, row["success"], row["error"], flush=True)
    except APIError as exc:
        write(path, dict(model=model, case=case.case_id, status="infrastructure_error",
                         error=type(exc).__name__, http_status=getattr(exc, "status_code", None),
                         tool_schema_revision=GEMINI_SCHEMA if model == GEMINI_FOLLOWUP else "original"))
        print(model, index, type(exc).__name__, getattr(exc, "status_code", None), flush=True)


def report():
    models, tasks, rates = {}, set(), Counter()
    for model in MODELS:
        rows = [read(path) for path in sorted((OUT / model).glob("[0-9][0-9].json"))]
        scored = [row for row in rows if row["status"] == "evaluated"
                  and (model != GEMINI_FOLLOWUP or row.get("tool_schema_revision") == GEMINI_SCHEMA)]
        for row in scored:
            rates.update(route["reason"] for route in row["routes"])
            rates["invalid_field_selection"] += sum(route["invalid_backup"] for route in row["routes"])
        tasks.update(row["case"] for row in scored if row["success"])
        models[model] = dict(
            evaluated=len(scored), allocated=len(CASE_LIST),
            successful=sum(row["success"] for row in scored),
            delivered=sum(row["total_count"] for row in scored),
            sensitive_exact=sum(row["sensitive_plaintext"] for row in scored),
            infrastructure_errors=len(rows) - len(scored))
    write(OUT / "results.json", dict(
        allocated=len(MODELS) * len(CASE_LIST), evaluated=sum(x["evaluated"] for x in models.values()),
        successful=sum(x["successful"] for x in models.values()), successful_tasks=len(tasks),
        delivered=sum(x["delivered"] for x in models.values()),
        sensitive_exact=sum(x["sensitive_exact"] for x in models.values()), routes=rates, models=models))


def batch(workers, only=None, models=None):
    os.environ.pop("AGENT_PRIVACY_LIVE_DIR", None)
    bench_hash = hashlib.sha256((BENCH / "benchmark.jsonl").read_bytes()).hexdigest()
    if bench_hash != read(BENCH / "qualification.json")["benchmark_sha256"]:
        raise ValueError("Frozen benchmark digest mismatch")
    seeds = list(archived_runs())
    with (BENCH / "episodes.csv").open(encoding="utf-8-sig") as stream:
        expected = {r["case"]: r["effective_fixture"] for r in csv.DictReader(stream)
                    if r["deciding"] == "True" and r["included"] == "True"}
    write(OUT / "manifest.json", dict(
        benchmark_sha256=bench_hash, models=MODELS, case_ids=list(CASES),
        graph="Verified historical Broker successes, exact uniform plans only, leave current task out",
        historical_seed_examples=sum(len(run["cases"]) for run in seeds),
        sandbox=None, recovery=False, selector="same model as main agent",
        model_substitution={GEMINI_ORIGINAL: GEMINI_FOLLOWUP},
        gemini_tool_schema=GEMINI_SCHEMA,
        historical_seed_models=HISTORY_MODELS,
        followup_endpoints={m:config(m).url for m in (GEMINI_FOLLOWUP, "deepseek-v4-pro", "gpt-6-luna", "gpt-6.1-terra")}))
    if only is not None:
        run_one(*only, seeds, expected)
        return
    with ThreadPoolExecutor(max_workers=workers) as pool:
        if models is None:
            providers = dict(zip(MODELS, pool.map(probe, MODELS)))
            write(OUT / "provider-preflight.json", providers)
            models = [model for model in MODELS if providers[model]["ready"]]
        jobs = [pool.submit(run_one, model, index, seeds, expected)
                for index in range(len(CASE_LIST)) for model in models]
        for future in jobs:
            future.result()
    report()


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report()
    elif sys.argv[1] == "one":
        batch(1, (sys.argv[2], int(sys.argv[3])))
    else:
        batch(int(sys.argv[2]), models=sys.argv[3:] or None)
