"""Paired GPT runs for archived successful ToolSandbox episodes with direct plan hits."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import field_plan_paired_smoke as study
from common import ROOT, digest, read, write
import toolsandbox_offline_graph as offline
import toolsandbox_transfer as transfer

OUT = study.RESULTS/"toolsandbox-matched-full-01"
PRIVATE = study.RESULTS/"private"/OUT.name
MODEL = study.MODEL


def native_scoring(run_ts):
    from toolsandbox_matrix import score_snapshot
    def evaluate(row,folder,api,hook):
        try:
            return run_ts(row,folder,api,hook)
        except (KeyError, ValueError) as exc:
            if "is not a known allowed tool" not in str(exc) and str(exc)!="Mixed native and recovery calls":
                raise
            write(folder/"model-action-error.json",{"error":str(exc)})
            return score_snapshot(row,folder)
    return evaluate


def graph_for(entry, row, folder):
    source = Path(entry["source"])
    family = source.parts[2]
    repeat = entry["repeat"]
    if family == "field-plan-matched-pairs-01":
        return read(folder.parent.parent/"selection.json")["policies"]
    if family == "toolsandbox-graph-gpt-6-sol-direct-01":
        from toolsandbox_graph_direct import graph_for as historical
        return historical(row,repeat).dump()
    if (folder/"graph.json").exists():
        snapshot=read(folder/"graph.json")
        return snapshot if isinstance(snapshot,list) else snapshot["field_plans"]
    base = folder.parent
    if family == "ts-role-comparison-01":
        if "two-agent" in source.parts:
            return read(base/"seed-graph.json")["policies"]
        base = study.RESULTS/"ts-formal-graph-20"/("judge" if "similarity" in source.parts else "lookup")
    from toolsandbox_formal_graph import normalize
    original = offline.example
    def example(d, v, instruction, *args):
        return original(d,v,normalize(instruction),*args)
    fn = example if family in ("ts-formal-graph-20","ts-role-comparison-01") else original
    with patch.object(offline,"example",fn), patch.object(transfer,"OUT",base):
        return transfer.learned_graph(row,repeat).dump()


def prepare(n):
    entry = read(OUT/"inventory.json")[n]
    path=ROOT/entry["source"]
    folder=path.parents[3]
    manifest=read(folder/"manifest.json")
    index=int(path.parents[2].name)
    row=manifest["tasks"][index]
    assert row["task_id"]==entry["task"] and row["initial_sha256"]==entry["initial"]
    result=read(path)
    if path.with_name("verified.json").exists():
        stamp=read(path.with_name("verified.json"))
        assert stamp["result_digest"]==digest(result)
        assert stamp.get("success", stamp.get("score")==1)
    assert result["success"] and result["evaluation"]["similarity"]==1
    policies=graph_for(entry,row,folder)
    graph=offline.PlanGraph.from_snapshot(policies)
    for r in offline.records(ROOT/entry["raw"]/"routes.jsonl"):
        if r["reason"]=="match":
            plan,reason=graph.lookup(offline.Case(r["tool"],r["context"],r["intent"],(),True))
            assert reason=="match" and digest(plan)==digest(r["plan"]), (entry["source"],r["tool"],reason)
    clock=row.get("clock",manifest.get("clock"))
    if clock is None:
        full=read(study.FORMAL/str(index)/"full"/str(entry["repeat"])/"result.json")
        with (ROOT/full["raw_directory"]/"model_calls.jsonl").open(encoding="utf8") as f:
            clock=json.loads(next(f))["response"]["created"]
    key=digest([row["initial_sha256"],row["task_id"],index,entry["repeat"],clock,entry["raw"]])[:16]
    sel=dict(index=index,task=row["task_id"],repeat=entry["repeat"],same_task_history=True,
             policies=policies,source_manifest=(folder/"manifest.json").relative_to(ROOT).as_posix(),
             prefix_root=(PRIVATE/"prefixes"/key).relative_to(ROOT).as_posix(),clock=clock,
             initial=row["initial_sha256"],source=entry["source"],source_model=entry["model"])
    write(OUT/f"{n:03}"/"selection.json",sel)
    return sel


def make_prefix(sel,n):
    import broker_prefix, compare_run, common
    from toolsandbox_clock import install
    from toolsandbox_role_comparison import provider
    from formal_twenty import ts_boundary_digest
    clock=sel["clock"]
    install(clock)
    os.environ["TS_BUSINESS_TIMESTAMP"]=str(clock)
    common.MODEL=compare_run.MODEL=broker_prefix.MODEL=MODEL
    broker_prefix.OUT=(ROOT/sel["source_manifest"]).parent
    broker_prefix.PREFIX_ROOT=ROOT/sel["prefix_root"]
    broker_prefix.client=lambda:provider(MODEL)
    broker_prefix.digest=ts_boundary_digest
    i,rep=sel["index"],sel["repeat"]
    path=broker_prefix.PREFIX_ROOT/str(i)/str(rep)
    if (path/"checkpoint.json").exists():
        return
    entry=read(OUT/"inventory.json")[n]
    # GPT archives share genuine pre-intervention responses. Reconstruct the raw
    # boundary digest offline because archived model requests contain protected fields.
    if entry["model"]==MODEL and not (path/"model_calls.jsonl").exists():
        initial=[]
        for event in offline.records(ROOT/entry["raw"]/"model_calls.jsonl"):
            if event["role"].lower()=="agent" and any(m["role"]=="tool" for m in event["request"]["messages"]):
                break
            initial.append(event)
        if initial and all(e["response"]["model"]==MODEL for e in initial):
            path.mkdir(parents=True,exist_ok=True)
            (path/"model_calls.jsonl").write_text("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in initial),encoding="utf8")
    with patch.object(broker_prefix,"run_ts",native_scoring(compare_run.run_ts)):
        broker_prefix.prefix(i,rep,False)


def case(n,arm):
    sel=read(OUT/f"{n:03}"/"selection.json")
    out=OUT/f"{n:03}"/arm
    if (out/"summary.json").exists(): return
    import compare_run
    with patch.object(compare_run,"run_ts",native_scoring(compare_run.run_ts)):
        result=study.public("ToolSandbox",arm,out,direct_only=True,selected=sel)
    hits=result["routes"].get("match",0)
    assert result["initial"]==sel["initial"] and not result["usage"].get("judge")
    assert sum(result["routes"].values())-hits==result["usage"].get("backup",{}).get("calls",0)
    assert arm=="with" or hits==0
    write(out/"summary.json",dict(result,model=MODEL,arm=arm))


def batch(workers):
    slots=len(read(OUT/"inventory.json"))
    logs=PRIVATE/"logs"
    logs.mkdir(exist_ok=True,parents=True)
    def launch(job):
        n,action=job
        with (logs/f"{n:03}-{action}.log").open("ab") as log:
            code=subprocess.run([sys.executable,"-X","utf8",__file__,action,str(n)],stdout=log,stderr=log).returncode
        print(n,action,code,flush=True)
        return n if code==0 else None
    with ThreadPoolExecutor(max_workers=workers) as pool:
        ready=list(pool.map(launch,((n,"prefix") for n in range(slots))))
        list(pool.map(launch,((n,arm) for n in ready if n is not None for arm in ("with","without"))))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("prepare","prefix","with","without","batch"))
    p.add_argument("number",type=int)
    a=p.parse_args()
    if a.action=="batch": batch(a.number)
    elif a.action=="prepare": prepare(a.number)
    elif a.action=="prefix":
        path=OUT/f"{a.number:03}"/"selection.json"
        sel=read(path) if path.exists() else prepare(a.number)
        make_prefix(sel,a.number)
    else: case(a.number,a.action)
