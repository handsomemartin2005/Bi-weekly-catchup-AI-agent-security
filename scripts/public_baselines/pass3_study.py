"""Freeze the expanded cohort and retain all three screening scores for every task."""
from common import MODEL, ROOT, RESULTS, read, write
from compare_run import OUT as ORIGINAL
from summarize import summarize

OUT = ORIGINAL.with_name("public-pass3-02")
METHODS = ("full", "allowlist", "redaction", "broker")


def freeze():
    original = read(ORIGINAL/"manifest.json")
    batches = dict(read(RESULTS/"study.json")["batches"])
    batches.update({"expand-ts-03":["ToolSandbox"], "expand-ts-04":["ToolSandbox"]})
    tasks = [dict(r, source="public-comparison-01") for r in original["tasks"]]
    known = {(r["benchmark"],r["task_id"]) for r in tasks}
    candidates = []
    for batch, allowed in batches.items():
        if batch.startswith("expand-"):
            summarize(RESULTS/batch)
        episodes = read(RESULTS/batch/"episodes.json")
        for bench, ids in read(RESULTS/batch/"candidates.json").items():
            if bench not in allowed:
                continue
            for name in ids:
                rows = sorted((r for r in episodes if (r["benchmark"],r["task_id"])==(bench,name)),key=lambda r:r["repeat"])
                if [r["repeat"] for r in rows]!=[1,2,3] or len({r["initial_sha256"] for r in rows})!=1:
                    raise ValueError(f"Incomplete screening for {name}")
                scores=[]
                for r in rows:
                    record=read(ROOT/r["paths"]["result"])
                    scores.append(record["evaluation"]["similarity"] if bench=="ToolSandbox" else int(record["success"]))
                qualified=any(r["success"] for r in rows)
                candidates.append(dict(benchmark=bench,task_id=name,batch=batch,scores=scores,
                                       qualified=qualified,paths=[r["paths"]["result"] for r in rows]))
                if qualified and (bench,name) not in known:
                    r=rows[0]
                    tasks.append(dict(index=len(tasks),benchmark=bench,task_id=name,batch=batch,paths=r["paths"],
                                      initial_sha256=r["initial_sha256"],source=OUT.name))
    if len({(r["benchmark"],r["task_id"]) for r in candidates})!=len(candidates):
        raise ValueError("Duplicate candidate")
    manifest=dict(original,tasks=tasks,criterion="at_least_one_official_success_in_three",model=MODEL)
    if (OUT/"manifest.json").exists() and read(OUT/"manifest.json")!=manifest:
        raise ValueError("Frozen cohort changed")
    write(OUT/"manifest.json",manifest)
    write(OUT/"rules.json",read(ORIGINAL/"rules.json"))
    write(OUT/"screening-scores.json",candidates)


def execute(index,repeat,method):
    import compare_run
    import broker_prefix
    row=read(OUT/"manifest.json")["tasks"][index]
    if row["source"]!=OUT.name:
        raise ValueError("Original allocations already evaluated")
    if row["benchmark"]=="ToolSandbox":
        import json,os
        from toolsandbox_clock import install
        with (ROOT/row["paths"]["requests_and_schemas"]).open(encoding="utf8") as log:
            timestamp=json.loads(next(log))["response"]["created"]
        os.environ["TS_BUSINESS_TIMESTAMP"]=str(timestamp)
        install(timestamp)
    if method=="prefix":
        broker_prefix.OUT=OUT
        checkpoint=ROOT/"benchmarks/results/private/broker-prefix-01"/str(index)/str(repeat)/"checkpoint.json"
        if not checkpoint.exists():
            broker_prefix.prefix(index,repeat,False)
        broker_prefix.prefix(index,repeat,True)
    elif method=="broker":
        import run_public_b7
        run_public_b7.OUT=OUT
        run_public_b7.run(index,repeat)
    else:
        compare_run.OUT=OUT
        compare_run.RAW=ROOT/"benchmarks/results/private/pass3-controls-02"
        compare_run.run(index,method,repeat,retry_errors=True)


if __name__=="__main__":
    import sys
    if sys.argv[1]=="freeze":
        freeze()
    else:
        execute(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3])
