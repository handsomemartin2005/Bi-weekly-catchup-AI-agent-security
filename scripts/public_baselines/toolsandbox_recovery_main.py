"""Swap the ToolSandbox acting model while retaining DeepSeek for all Broker roles."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from unittest.mock import patch

import broker_prefix
import common
import compare_run
import run_public_b7
import toolsandbox_denial_recovery as recovery
import toolsandbox_transfer as transfer
from toolsandbox_role_comparison import LIVE_TASKS, MODELS, OUT, RAW, query


def trial(arm,model,index,n):
    base = OUT/"main"/model
    raw = RAW/"main"/model
    spec = dict(common.read(recovery.SOURCE/"manifest.json"), model=model, simulated_user=MODELS[0],
                field_judge=MODELS[0], active_indices=list(LIVE_TASKS))
    for dest in (base/"review",base/"review/graph",base/"review/full"):
        recovery.bind(dest/"manifest.json", spec)
        recovery.bind(dest/"rules.json",common.read(recovery.SOURCE/"graph/rules.json"))
    default = common.completion
    def switched(api,folder,role,messages,tools=None,**kwargs):
        if str(role).lower()!="agent":
            return default(api,folder,role,messages,tools,**kwargs)
        req=dict(messages=messages,temperature=0,max_tokens=2048)
        if tools:
            req["tools"]=tools
        reply,record=query(model,dict(req,**kwargs))
        run_public_b7.jsonl(folder/"model_calls.jsonl",dict(role=role,**record))
        return reply
    prefix=broker_prefix.prefix
    def check(*args,**kwargs):
        return prefix(*args,**kwargs,model_for_role=lambda role:model if str(role).lower()=="agent" else MODELS[0])
    with ExitStack() as stack:
        for module in (transfer,broker_prefix,run_public_b7,compare_run):
            stack.enter_context(patch.object(module,"MODEL",model))
        stack.enter_context(patch.object(common,"completion",switched))
        stack.enter_context(patch.object(compare_run,"completion",switched))
        stack.enter_context(patch.object(broker_prefix,"prefix",check))
        if arm=="full":
            transfer.OUT,transfer.RAW=base/"review",raw/"review"
            transfer.one("full",index,n)
        else:
            with patch.object(recovery,"STUDY",base),patch.object(recovery,"RAW",raw):
                recovery.trial("review",index,n)


def pair(slot):
    m,i,n=slot
    for arm in ("full","review"):
        log=RAW/"logs"/f"main-{arm}-{m}-{i}-{n}.log"
        log.parent.mkdir(parents=True,exist_ok=True)
        with log.open("a",encoding="utf8") as stream:
            subprocess.run([sys.executable,__file__,arm,m,str(i),str(n)],stdout=stream,stderr=subprocess.STDOUT,check=True)


if __name__=="__main__":
    if len(sys.argv)==5:
        trial(sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]))
    else:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(pair,[(m,i,n) for n in (1,2,3) for i in LIVE_TASKS for m in MODELS[1:]]))
