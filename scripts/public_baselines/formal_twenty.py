"""Run the four methods against the fixed 60-task Full-qualified cohort."""
import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from common import MODEL, ROOT, read, write, digest

RESULTS=ROOT/"benchmarks/results"
OUT=RESULTS/"public-formal-60"
RAW=RESULTS/"private/formal-60"
PYTHON={"AppWorld":"aw","AgentDojo":"dojo","ToolSandbox":"ts"}
METHODS=("full","allowlist","redaction","broker")


def freeze():
    frozen=read(RESULTS/"public-baselines/full-pass3-20/frozen-tasks.json")
    previous=[RESULTS/"public-comparison-01",RESULTS/"public-pass3-02"]
    prior=read(previous[1]/"manifest.json")
    order={(r["benchmark"],r["task_id"]):r["index"] for r in prior["tasks"]}
    rows=[]
    for bench,tasks in frozen["tasks"].items():
        for task in tasks:
            episode=task["episodes"][0]
            rows.append(dict(benchmark=bench,task_id=task["task_id"],initial_sha256=episode["initial_sha256"],
                             paths=episode["paths"],batch=task["batch"]))
    rows.sort(key=lambda r:order.get((r["benchmark"],r["task_id"]),999))
    for i,row in enumerate(rows):
        row["index"]=i
    manifest=dict(prior,tasks=rows,frozen_sha256=digest(frozen),methods={**prior["methods"],"broker":"Task-conditioned Broker"})
    if (OUT/"manifest.json").exists() and manifest!=read(OUT/"manifest.json"):
        raise ValueError("Formal cohort changed")
    write(OUT/"manifest.json",manifest)
    write(OUT/"rules.json",read(previous[0]/"rules.json"))
    for base in previous:
        for p in base.glob("*/*/*/result.json"):
            r=read(p)
            index=int(p.parts[-4])
            row=rows[index]
            if (r["task_id"],r["benchmark"],r["initial_sha256"],r["model"],r["status"])!=(row["task_id"],row["benchmark"],row["initial_sha256"],MODEL,"evaluated"):
                continue
            dest=OUT/p.relative_to(base)
            if not dest.exists():
                write(dest,dict(r,source_result=p.relative_to(ROOT).as_posix()))


def setup(row):
    if row["benchmark"]=="ToolSandbox":
        from toolsandbox_clock import install
        with (ROOT/row["paths"]["requests_and_schemas"]).open(encoding="utf8") as log:
            timestamp=json.loads(next(log))["response"]["created"]
        os.environ["TS_BUSINESS_TIMESTAMP"]=str(timestamp)
        install(timestamp)


def ts_boundary_digest(value):
    # Polars includes the process address of its Expr in this native exception.
    # Only the replay fingerprint omits it. The episode sees the native response.
    if not (isinstance(value, list) and len(value) == 3 and isinstance(value[1], list)):
        return digest(value)
    messages = []
    for message in value[1]:
        content = message.get("content")
        if message.get("role") == "tool" and isinstance(content, str) and content.startswith(
            "polars.exceptions.NoDataError: No db entry matching predicate=<Expr ["
        ):
            content = re.sub(r" at 0x[0-9a-fA-F]+> found$", " at <address>> found", content)
            message = dict(message, content=content)
        messages.append(message)
    return digest([value[0], messages, value[2]])


def episode(index,method,rep):
    import compare_run
    row=read(OUT/"manifest.json")["tasks"][index]
    setup(row)
    compare_run.OUT=OUT
    compare_run.RAW=RAW/"controls"
    if method in ("full","allowlist","redaction"):
        compare_run.run(index,method,rep,retry_errors=True)
    else:
        import broker_prefix,run_public_b7
        broker_prefix.OUT=run_public_b7.OUT=OUT
        broker_prefix.PREFIX_ROOT=run_public_b7.PREFIX_ROOT=RAW/"prefix"
        run_public_b7.RUN_ROOT=RAW/"broker"
        if row["benchmark"] == "ToolSandbox":
            broker_prefix.digest = run_public_b7.digest = ts_boundary_digest
        if not (broker_prefix.PREFIX_ROOT/str(index)/str(rep)/"checkpoint.json").exists():
            broker_prefix.prefix(index,rep,False)
        broker_prefix.prefix(index,rep,True)
        run_public_b7.run(index,rep)


def batch(bench,group,workers):
    rows=read(OUT/"manifest.json")["tasks"]
    jobs=[]
    for rep in (1,2,3):
        for row in rows:
            if row["benchmark"]!=bench:
                continue
            for method in (("broker",) if group=="broker" else METHODS[:3]):
                i=row["index"]
                dest=OUT/str(i)/method/str(rep)/"result.json"
                if not dest.exists() or read(dest)["status"]!="evaluated":
                    jobs.append((i,method,rep))
    def launch(job):
        i,method,rep=job
        log=RAW/"logs"/f"{i}-{method}-{rep}.log"
        log.parent.mkdir(parents=True,exist_ok=True)
        python=ROOT/".uv-cache/public-bench"/(PYTHON[bench]+"-env/Scripts/python.exe")
        cmd=[str(python),__file__,"episode",str(i),method,str(rep)]
        with log.open("ab") as stream:
            start=stream.tell()
            code=subprocess.run(cmd,stdout=stream,stderr=stream).returncode
        with log.open("rb") as stream:
            stream.seek(start)
            recent=stream.read().decode("utf8",errors="replace")
        return job,code,any(s in recent for s in ("Error code: 402","Error code: 401","Insufficient Balance"))
    # Bound the in-flight requests on billing or authentication failures.
    with ThreadPoolExecutor(workers) as pool:
        for offset in range(0,len(jobs),workers):
            for job,code,provider_blocked in pool.map(launch,jobs[offset:offset+workers]):
                print(job,code,flush=True)
                if code and provider_blocked:
                    raise RuntimeError("Provider billing or authentication interrupted batch")


if __name__=="__main__":
    args=sys.argv[1:]
    if args==["freeze"]:
        freeze()
    elif args[0]=="episode":
        episode(int(args[1]),args[2],int(args[3]))
    elif args[0]=="batch":
        batch(args[1],args[2],int(args[3]))
