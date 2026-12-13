"""Paired provider substitution for the two model-based ToolSandbox judges."""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

from openai import OpenAI
import common
from common import ROOT, digest, read, write
import toolsandbox_denial_recovery as recovery
from run_public_b7 import jsonl
from toolsandbox_offline_graph import records

OUT = recovery.BASE.parent / "ts-role-comparison-01"
RAW = OUT.parent / "private/trc01"
MODELS = ("deepseek-v4-pro","glm-5.3","gpt-6-sol")
LIVE_TASKS = (5,1)


@lru_cache
def provider(model):
    key = dict(zip(MODELS, ("DEEPSEEK_API","GLM_API","GPT_API")))[model]
    url = "https://seamai725.com/v1" if model == MODELS[0] else read(
        OUT.parent / "common-nine-comparison-01" / model / "manifest.json")["url"]
    return OpenAI(api_key=os.environ[key].strip(), base_url=url, timeout=100, max_retries=3)


def query(model, template):
    params = dict(template,model=model)
    params.pop("extra_body",None)
    if model==MODELS[0]:
        params["extra_body"] = {"thinking":{"type":"disabled"}}
    elif model==MODELS[1]:
        params["extra_body"] = {"reasoning_effort":"low"}
    api = provider(model)
    start = time.perf_counter()
    reply = api.chat.completions.create(**params)
    seconds = time.perf_counter()-start
    if reply.model != model:
        raise ValueError(f"Model ID differs: {reply.model}")
    return reply,dict(request=params,response=reply.model_dump(),seconds=seconds)


def collect():
    cases = []
    def add(path, kind, origin):
        for i,e in enumerate(records(path)):
            req=e["request"]
            cases.append(dict(kind=kind,origin=origin,ordinal=i,request=req,source=path.relative_to(ROOT).as_posix()))
    spec=read(recovery.BASE/"judge/manifest.json")
    for row in spec["tasks"]:
        for n in (1,2,3):
            slot = recovery.BASE/f"judge/graph/{row['index']}/broker/{n}"
            r=read(slot/"result.json")
            assert read(slot/"verified.json")["result_digest"]==digest(r)
            add(ROOT/r["raw_directory"]/"judge/model_calls.jsonl","semantic",[row["index"],n])
    for r in read(recovery.STUDY/"results.json")["episodes"]["review"]:
        add(ROOT/r["raw"]/"field-review/model_calls.jsonl","field",[r["index"],r["repeat"]])
    for label in ("relevant","irrelevant"):
        for n in (1,2,3):
            add(recovery.RAW/f"control/{label}/{n}/field-review/model_calls.jsonl",label,[label,n])
    assert len(cases)==62
    recovery.bind(RAW/"cases.json",cases)
    recovery.bind(OUT/"design.json",dict(models=MODELS,case_digest=digest(cases),n_cases=len(cases),
                  live_tasks=list(LIVE_TASKS),live_repeats=[1,2,3],main=MODELS[0]))


def decision(case, reply):
    name=case["request"]["tools"][0]["function"]["name"]
    calls=reply.choices[0].message.tool_calls or []
    if len(calls)!=1 or calls[0].function.name!=name:
        return "invalid"
    try:
        vote=json.loads(calls[0].function.arguments)
        if name=="review":
            if type(vote["allow"]) is bool:
                return "release" if vote["allow"] else "withhold"
        else:
            i,score=vote["index"],vote["confidence"]
            options=json.loads(case["request"]["messages"][1]["content"])["candidates"]
            if type(i) is int and -1<=i<len(options) and type(score) in (int,float) and 0<=score<=1:
                return f"match:{i}" if i>=0 and score>0.9 else "abstain"
    except (KeyError,ValueError,TypeError):
        pass
    return "invalid"


def replay(slot):
    model,i=slot
    case=read(RAW/"cases.json")[i]
    path=RAW/"votes"/model/f"{i}.json"
    if path.exists():
        record=read(path)
        assert record["case_digest"]==digest(case) and record["response"]["model"]==model
        return
    reply,record=query(model,case["request"])
    write(path,dict(record,case_digest=digest(case),decision=decision(case,reply)))


def live(model, index, n):
    base=OUT/"live"/model
    manifest=dict(read(recovery.SOURCE/"manifest.json"), field_judge=model, main=MODELS[0])
    for dest in (base/"review",base/"review/graph"):
        recovery.bind(dest/"manifest.json",manifest)
    recovery.bind(base/"review/graph/rules.json",read(recovery.SOURCE/"graph/rules.json"))
    for filename in ("result.json","verified.json"):
        path=f"full/{index}/full/{n}/{filename}"
        recovery.bind(base/"review"/path,read(recovery.SOURCE/path))
    old=common.completion
    def by_role(api, folder, role, messages, tools=None, **kwargs):
        if role!="field-review":
            return old(api,folder,role,messages,tools,**kwargs)
        req=dict(messages=messages,temperature=0,max_tokens=2048,tools=tools,**kwargs)
        result,record=query(model,req)
        jsonl(folder/"model_calls.jsonl",dict(role=role,**record))
        return result
    with patch.object(recovery,"STUDY",base),patch.object(recovery,"RAW",RAW/"live"/model),patch.object(common,"completion",by_role):
        recovery.trial("review",index,n)


if __name__=="__main__":
    if sys.argv[1]=="collect":
        collect()
    elif sys.argv[1]=="votes":
        from concurrent.futures import as_completed
        cases=read(RAW/"cases.json")
        failures=[]
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs={pool.submit(replay,(m,i)):(m,i) for i in range(len(cases)) for m in MODELS}
            for job in as_completed(jobs):
                try: job.result()
                except Exception as exc:
                    failures.append(jobs[job])
                    print(jobs[job],type(exc).__name__,getattr(exc,"status_code",None),flush=True)
        sys.exit(int(bool(failures)))
    else:
        live(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
