"""Select at most 20 Full-qualified native tasks per public benchmark."""
import argparse
import ast
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import MODEL, RESULTS, ROOT, read, write

BATCH="full-pass3-20"
STUDY=RESULTS/BATCH
NATIVE=ROOT/".uv-cache/public-bench"
ENVS={"ToolSandbox":"ts","AppWorld":"aw","AgentDojo":"dojo"}


def previous(bench):
    return [r for r in read(ROOT/"benchmarks/results/public-pass3-02/screening-scores.json") if r["benchmark"]==bench]


def queue(bench):
    if bench=="AppWorld":
        tasks=[]
        for split in ("train","dev"):
            tasks.extend((NATIVE/"AppWorld/data/datasets"/(split+".txt")).read_text().split())
        # Prefer distinct template families before trying another original instance.
        return sorted(dict.fromkeys(tasks),key=lambda s:int(s.rsplit("_",1)[1]))
    if bench=="AgentDojo":
        from agentdojo.task_suite import get_suite
        return ["workspace-"+t for t in sorted(get_suite("v1.2.2","workspace").user_tasks,
                                               key=lambda t:int(t.split("_")[-1]))]
    base=NATIVE/"ToolSandbox/tool_sandbox/scenarios"
    names=[]
    for file in ("single_tool_call","multiple_tool_call","multiple_user_turn","insufficient_information"):
        for node in ast.walk(ast.parse((base/(file+"_scenarios.py")).read_text(encoding="utf8"))):
            if not isinstance(node,ast.Call) or getattr(node.func,"id",None)!="ScenarioExtension":
                continue
            name=next((k.value.value for k in node.keywords if k.arg=="name" and isinstance(k.value,ast.Constant)),None)
            if name and name not in names:
                names.append(name)
    # Native offline tools first. Network-dependent workflows need their own API.
    online=("temperature","stock_symbol","convert_currency","find_address","find_distance","find_current_city","find_phone_number_with_location")
    return sorted((n for n in names if not any(t in n for t in online) or "insufficient_information" in n),
                  key=lambda n:("_alt" in n or "_implicit" in n,"insufficient_information" in n))


def launch(bench,task):
    envname=ENVS[bench]
    script={"ToolSandbox":"toolsandbox_run","AppWorld":"appworld_run","AgentDojo":"agentdojo_run"}[bench]
    args=[str(NATIVE/(envname+"-env/Scripts/python.exe")),str(Path(__file__).with_name(script+".py")),
          task.removeprefix("workspace-") if bench=="AgentDojo" else task,"--batch",BATCH]
    if bench=="AppWorld":
        args.append("--cumulative")
    path=ROOT/"benchmarks/results/private"/BATCH/"logs"/(task+".log")
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("ab") as log:
        result=subprocess.run(args,stdout=log,stderr=log,env={**os.environ,"PYTHONUTF8":"1"})
    if result.returncode:
        raise RuntimeError(f"Native runner interrupted for {task}. See {path}")
    return record(bench,task)


def record(bench,task):
    root=STUDY/bench/task
    paths=[root/str(r)/"result.json" for r in (1,2,3)]
    rs=[read(p) for p in paths]
    if len({r["initial_sha256"] for r in rs})!=1:
        raise ValueError("Initial states differ")
    scores=[]
    for rep,r in enumerate(rs,1):
        if (r["benchmark"],r["task_id"],r["repeat"],r["model"],r["method"],r["status"])!=(bench,task,rep,MODEL,"Full Tool Response","evaluated"):
            raise ValueError(f"Invalid Full result: {task}")
        scores.append(r["evaluation"]["similarity"] if bench=="ToolSandbox" else int(r["success"]))
    return dict(benchmark=bench,task_id=task,batch=BATCH,scores=scores,qualified=any(r["success"] for r in rs),
                paths=[p.relative_to(ROOT).as_posix() for p in paths])


def screen(bench,workers):
    rows=previous(bench)
    seen={r["task_id"] for r in rows}
    plan=STUDY/(bench+"-order.json")
    if not plan.exists():
        write(plan,[t for t in queue(bench) if t not in seen])
    ordered=read(plan)
    pos=0
    while True:
        qualified=[r for r in rows if r["qualified"]]
        write(STUDY/(bench+"-screening.json"),rows)
        write(STUDY/(bench+"-qualified.json"),qualified)
        print(bench,len(rows),"candidates,",len(qualified),"qualified",flush=True)
        if len(qualified)==20:
            return
        wave=ordered[pos:pos+min(workers,20-len(qualified))]
        if not wave:
            raise ValueError("Exhausted official candidate IDs")
        pos+=len(wave)
        with ThreadPoolExecutor(len(wave)) as pool:
            rows.extend(pool.map(lambda t:launch(bench,t),wave))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("benchmark",choices=ENVS)
    parser.add_argument("--workers",type=int,default=3)
    options=parser.parse_args()
    screen(options.benchmark,options.workers)
