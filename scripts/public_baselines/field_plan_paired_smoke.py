"""Compare frozen plan retrieval and per-response GPT selection with native validation."""
import argparse
from collections import Counter
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import common
from common import digest, read, write
import toolsandbox_offline_graph as offline
from field_plan_router import propose_fields
from toolsandbox_semantic import judge

MODEL = "gpt-6-sol"
RESULTS = ROOT / "benchmarks/results"
STUDY = "field-plan-selection-paired-01"
FORMAL = RESULTS / "public-formal-60"


def usage(rows):
    totals = {}
    for event in rows:
        response = event["response"]
        if response["model"] != MODEL:
            raise ValueError("Unexpected model")
        u = response["usage"]
        totals.setdefault(event["role"].lower(), Counter()).update(
            calls=1, input_tokens=u["prompt_tokens"], output_tokens=u["completion_tokens"])
    return totals


def public(bench, arm, out, *, direct_only=False, selected=None):
    import b7_accounting
    import broker_prefix
    import compare_run
    import compare_summary
    import field_plan_router
    import formal_twenty
    import run_public_b7
    import toolsandbox_transfer as transfer
    from toolsandbox_role_comparison import provider

    common.MODEL = compare_run.MODEL = broker_prefix.MODEL = run_public_b7.MODEL = MODEL
    i = selected["index"] if selected else {"ToolSandbox": 0, "AgentDojo": 1}[bench]
    repeat = selected["repeat"] if selected else 1
    manifest = read(ROOT / selected["source_manifest"]) if selected and selected.get("source_manifest") else read(FORMAL / "manifest.json")
    row = manifest["tasks"][i]
    if row["benchmark"] != bench:
        raise ValueError("Unexpected frozen task")
    oldprefix = RESULTS / "private/field-kg-paired-smoke-gpt-6-sol-01" / bench / "prefix"
    if selected:
        oldprefix = ROOT / selected["prefix_root"]
    checkpoint = read(oldprefix / str(i) / str(repeat) / "checkpoint.json")
    assert checkpoint["model"] == MODEL and checkpoint["initial_sha256"] == row["initial_sha256"]
    if selected:
        policies = selected["policies"]
        if bench == "AgentDojo":
            import agentdojo_graph_rerun
    elif bench == "ToolSandbox":
        train = RESULTS / "toolsandbox-clarification-02/19"
        snapshot = read(train / "graph.json")
        assert digest(snapshot) == read(train / "manifest.json")["graph_digest"]
        policies = snapshot["field_plans"]
    else:
        import agentdojo_graph_rerun
        snapshot = read(RESULTS / "agentdojo-graph-rerun-gpt-6-sol-01-direct-fields/seeds" / f"{i}.json")
        assert snapshot["excluded_task"] == row["task_id"]
        policies = snapshot["policies"]
    if not selected or not selected["same_task_history"]:
        assert all(task.split("::")[-1] != row["task_id"] for p in policies for task, _ in p["sources"])
    graph = offline.PlanGraph.from_snapshot(policies if arm == "with" else [])
    cfg = dict(manifest, model=MODEL, semantic_judge=arm=="with" and not direct_only, backup_field_options="function-v3",
               direct_field_delivery=False, plan_count=len(graph.dump()), plan_digest=digest(graph.dump()))
    for dest in (out, out/"graph"):
        write(dest/"manifest.json", cfg)
        write(dest/"rules.json", read(FORMAL/"rules.json"))
    if selected and selected.get("clock") is not None:
        import os
        from toolsandbox_clock import install
        os.environ["TS_BUSINESS_TIMESTAMP"] = str(selected["clock"])
        install(selected["clock"])
    else:
        formal_twenty.setup(row)
    transfer.OUT = out
    transfer.RAW = RESULTS / "private" / out.relative_to(RESULTS)
    from shutil import copyfile
    prefix = transfer.RAW / "prefix" / str(i) / str(repeat)
    prefix.mkdir(parents=True, exist_ok=True)
    for name in ("checkpoint.json", "model_calls.jsonl"):
        copyfile(oldprefix/str(i)/str(repeat)/name, prefix/name)
    def lookup(*args, **kwargs):
        def choose(g, case, reason, instruction, api, folder, completion, options):
            return judge(g, case, reason, instruction, api, folder, completion, options=frozenset(options))
        return propose_fields(*args, **kwargs, judge_plan=choose)
    slot = out/"graph"/str(i)/"broker"/str(repeat)
    started = perf_counter()
    with patch.object(transfer, "prepare_prefix", lambda *_: None), patch.object(field_plan_router, "propose_fields", lookup):
        transfer.run_broker("graph", row, repeat, provider(MODEL), compare_run.run_ts, plan_graph=graph)
    elapsed = perf_counter()-started
    res = read(slot/"result.json")
    compare_summary.OUT = b7_accounting.OUT = out/"graph"
    assert compare_summary.recheck(row, res) == res["success"]
    verification = b7_accounting.inspect(res, index=i)
    raw = ROOT/res["raw_directory"]
    routes = offline.records(raw/"routes.jsonl")
    events = [e for p in (raw,raw/"judge",raw/"backup") for e in offline.records(p/"model_calls.jsonl")]
    return dict(task=row["task_id"], initial=row["initial_sha256"], prefix=verification["prefix_digest"],
                success=res["success"], sensitive_exact=verification["disclosure"].get("sensitive_exact",0),
                routes=Counter(r["reason"] for r in routes), invalid=sum(r["invalid_backup"] for r in routes),
                usage=usage(events), trials=sum(res["trials"].values()), elapsed=elapsed, plans=len(graph.dump()))


def synthetic(arm, out, *, direct_only=False, selected=None):
    from scripts import run_frozen_graph_direct as synth
    from scripts import run_vendor_counts as counts
    from agent_privacy.experiments.dataset import read_dataset
    from agent_privacy.experiments.variants import StudyEngine
    case = synth.CASE_LIST[selected["index"]] if selected else read_dataset(RESULTS/"phase5-pilot-20261118-inputs/tasks.jsonl")[0]
    graph = offline.PlanGraph()
    if arm == "with":
        if selected:
            graph = offline.PlanGraph.from_snapshot(selected["policies"])
        else:
            graph.learn(r for r in synth.archived_runs() if r["task"] != case.case_id)
    cfg = synth.config(MODEL)
    api = synth.api_for(cfg)
    raw = RESULTS/"private"/out.relative_to(RESULTS)
    from uuid import uuid4
    raw = raw/uuid4().hex
    raw.mkdir(parents=True)
    routes = []

    class Proposed(StudyEngine):
        previous = ""
        def _protect(self, mission, task, state, env, captured, **kwargs):
            if kwargs.get("request_id") is not None or kwargs.get("desired") is not None:
                return super()._protect(mission, task, state, env, captured, **kwargs)
            tool = captured.normalized.envelope.tool_name
            paths = dict(synth.field_paths(synth.SCHEMAS[tool]["output"]))
            options_by_id = {str(f.field_id): paths[captured.contract.canonical_names[f.field_id]]
                             for f in captured.normalized.field_registry.fields}
            options = sorted(set(options_by_id.values()))
            allowed, route = propose_fields(graph, synth.goal(task), tool, synth.signature(options),
                synth.schema_for(tool), {}, self.previous, options, api, raw, common.completion,
                semantic_judge=arm=="with" and not direct_only, option_format="function-v3",
                judge_plan=lambda g,c,r,t,a,f,fn,opts: judge(g,c,r,t,a,f,fn,options=frozenset(opts)))
            self.previous = tool
            routes.append(route)
            desired = {fid:"EXACT" if path in allowed else "WITHHELD" for fid,path in options_by_id.items()}
            return super()._protect(mission, task, state, env, captured, force=True, desired=desired)

    started = perf_counter()
    from hashlib import sha256
    secret = (sha256(b"synthetic paired vendor counts fixture v1").digest() if selected
              else (RESULTS/"private/phase5-pilot-20261118.key").read_bytes())
    with patch.object(counts, "StudyEngine", Proposed):
        row = counts.execute(ROOT, case, "B7", cfg, secret)
    elapsed = perf_counter()-started
    if row["calls"] and row["model_ids"] != [MODEL]:
        raise ValueError("Synthetic main model mismatch")
    u = usage(e for dest in (raw/"judge",raw/"backup") for e in offline.records(dest/"model_calls.jsonl"))
    u["agent"] = dict(calls=row["calls"], **{k:sum(v[k] for v in row["usage"]) if all(v[k] is not None for v in row["usage"]) else None for k in ("input_tokens","output_tokens")})
    write(raw/"routes.json", routes)
    return dict(task=case.case_id, initial=row["effective_input"], success=row["success"], error=row["error"],
                sensitive_exact=row["sensitive_plaintext"], routes=Counter(r["reason"] for r in routes),
                invalid=sum(r["invalid_backup"] for r in routes), usage=u, trials=row["actual_m9_trials"],
                elapsed=elapsed, plans=len(graph.dump()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", choices=("Synthetic","ToolSandbox","AgentDojo"))
    parser.add_argument("arm", choices=("with","without"))
    parser.add_argument("--direct-only", action="store_true",
                        help="Use the unique local match or go straight to the field selector.")
    args = parser.parse_args()
    common.MODEL = MODEL
    study = "field-plan-direct-match-paired-01" if args.direct_only else STUDY
    out = RESULTS/study/args.benchmark/args.arm
    path = out/"summary.json"
    if not path.exists():
        result = (synthetic(args.arm, out, direct_only=args.direct_only) if args.benchmark=="Synthetic"
                  else public(args.benchmark, args.arm, out, direct_only=args.direct_only))
        if args.direct_only:
            decisions = sum(result["routes"].values())
            hits = result["routes"].get("match", 0)
            if result["usage"].get("judge", {}).get("calls", 0) or decisions-hits != result["usage"].get("backup", {}).get("calls", 0):
                raise ValueError("Expected one selector call per miss and no model-based matching.")
        write(path, dict(model=MODEL, benchmark=args.benchmark, arm=args.arm, **result))
    print(read(path), flush=True)
