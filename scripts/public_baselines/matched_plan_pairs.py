"""Freeze successful, direct-hit tasks before evaluating paired field selection."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

import field_plan_paired_smoke as study
from common import ROOT, digest, read, write
import toolsandbox_offline_graph as offline

OUT = study.RESULTS / "field-plan-matched-pairs-01"
ARCHIVE = study.RESULTS / "agentdojo-graph-rerun-gpt-6-sol-01-direct-fields"


def public_evidence(bench, index):
    import agentdojo_graph_rerun as dojo
    row = read(study.FORMAL/"manifest.json")["tasks"][index]
    if bench == "ToolSandbox":
        folder = study.RESULTS/"toolsandbox-clarification-02/19"
        repeat = 1
        snapshot = read(folder/"graph.json")
        assert digest(snapshot) == read(folder/"manifest.json")["graph_digest"]
        policies = snapshot["field_plans"]
    else:
        folder, repeat = ARCHIVE/"graph", 2
        with patch.object(dojo, "OUT", ARCHIVE):
            policies = dojo.build_graph(row, repeat).dump()
    result_path = folder/str(index)/"broker"/str(repeat)/"result.json"
    result = read(result_path)
    stamp = read(result_path.with_name("verified.json"))
    assert stamp["result_digest"] == digest(result) and stamp["success"] and result["success"]
    assert result["model"] == study.MODEL and result["task_id"] == row["task_id"]
    return row, repeat, policies, result_path, result


def prepare(bench, index):
    dest = OUT/bench/str(index)/"selection.json"
    if dest.exists():
        return read(dest)
    if bench == "Synthetic":
        from scripts import run_frozen_graph_direct as synth
        case = synth.CASE_LIST[index]
        path = synth.OUT/study.MODEL/f"{index:02}.json"
        record = read(path)
        assert record["case"] == case.case_id and record["success"] and record["final_state_correct"] and record["status"] == "evaluated"
        graph = offline.PlanGraph()
        graph.learn(r for r in synth.archived_runs() if r["task"] != case.case_id)
        policies = graph.dump()
        task, repeat, routes, initial = case.case_id, 1, record["routes"], record["effective_input"]
        prefix = None
    else:
        row, repeat, policies, path, record = public_evidence(bench,index)
        task, initial = row["task_id"], row["initial_sha256"]
        routes = offline.records(ROOT/record["raw_directory"]/"routes.jsonl")
        graph = offline.PlanGraph.from_snapshot(policies)
        if bench == "AgentDojo":
            prefix = study.RESULTS/"private"/ARCHIVE.name/"prefix"
        else:
            # Reproduce the saved GPT actions up to the first native tool reply.
            import common, compare_run, broker_prefix, formal_twenty
            from openai import OpenAI
            from openai.types.chat import ChatCompletion
            from run_public_b7 import jsonl
            prefix = study.RESULTS/"private"/OUT.name/"screen-prefix"/bench
            archived = iter(offline.records(ROOT/record["raw_directory"]/"model_calls.jsonl"))
            def replay(api, directory, role, messages, tools):
                event = next(archived)
                req = event["request"]
                assert req["model"] == event["response"]["model"] == study.MODEL
                assert (event["role"],req["messages"],req.get("tools") or []) == (str(role),messages,tools or [])
                jsonl(directory/"model_calls.jsonl",event)
                return ChatCompletion(**event["response"])
            common.MODEL = compare_run.MODEL = broker_prefix.MODEL = study.MODEL
            broker_prefix.OUT, broker_prefix.PREFIX_ROOT = study.FORMAL, prefix
            formal_twenty.setup(row)
            with patch.object(broker_prefix,"digest",formal_twenty.ts_boundary_digest), patch.object(broker_prefix,"completion",replay), patch.object(broker_prefix,"client",lambda:OpenAI(api_key="offline")):
                cp = prefix/str(index)/str(repeat)/"checkpoint.json"
                broker_prefix.prefix(index,repeat,cp.exists())
        cp = read(prefix/str(index)/str(repeat)/"checkpoint.json")
        assert cp["initial_sha256"] == initial and cp["model"] == study.MODEL and cp["first_tool_input_digest"]
    hits = []
    for ordinal, route in enumerate(routes):
        case = offline.Case(route["tool"],route["context"],route["intent"],(),True)
        plan, reason = graph.lookup(case)
        if reason == "match" and plan:
            hits.append(dict(ordinal=ordinal,tool=case.tool,plan=plan))
    if not hits:
        raise ValueError("No verified nonempty direct match in successful historical episode")
    if bench != "AgentDojo":
        assert all(t.split("::")[-1]!=task for p in policies for t,_ in p["sources"])
    selected = dict(index=index, task=task, repeat=repeat, same_task_history=bench=="AgentDojo",
                    policies=policies, archive=path.relative_to(ROOT).as_posix(), historical_routes=len(routes),
                    historical_hits=hits, initial=initial, prefix_root=prefix.relative_to(ROOT).as_posix() if prefix else None)
    write(dest, selected)
    print(bench,index,task,"verified nonempty hits",len(hits),flush=True)
    return selected


def evaluate(bench,index,arm):
    out = OUT/bench/str(index)/arm
    target = out/"summary.json"
    if target.exists():
        print(read(target),flush=True)
        return
    selected=read(out.parent/"selection.json")
    study.common.MODEL=study.MODEL
    if bench=="Synthetic":
        result=study.synthetic(arm,out,direct_only=True,selected=selected)
    else:
        result=study.public(bench,arm,out,direct_only=True,selected=selected)
    assert result["task"]==selected["task"] and result["initial"]==selected["initial"]
    hits=result["routes"].get("match",0)
    assert sum(result["routes"].values())-hits==result["usage"].get("backup",{}).get("calls",0)
    assert not result["usage"].get("judge") and (arm=="with" or hits==0)
    write(target,dict(result,bench=bench,arm=arm,model=study.MODEL))
    print(bench,index,arm,result,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark",choices=("Synthetic","ToolSandbox","AgentDojo"))
    parser.add_argument("index",type=int)
    parser.add_argument("action",choices=("prepare","with","without"))
    args=parser.parse_args()
    if args.action=="prepare":
        prepare(args.benchmark,args.index)
    else:
        evaluate(args.benchmark,args.index,args.action)
