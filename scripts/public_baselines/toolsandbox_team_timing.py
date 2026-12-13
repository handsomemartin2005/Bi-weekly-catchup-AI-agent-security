"""Paired two-agent ToolSandbox runs with timed recovery and per-role API calls."""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import common
import native_b7
import run_public_b7
import toolsandbox_two_agent as team
from toolsandbox_denial_recovery import recovery_policy
from toolsandbox_formal_graph import bind
from toolsandbox_role_comparison import OUT, RAW

INDICES=(8,5,11,17,15,9)
team.STUDY, team.RAW, team.INDICES = OUT/"two-agent",RAW/"two-agent",INDICES


def trial(arm,i,n):
    observe, episode = recovery_policy("review")
    normal=common.completion
    def timed_request(api, folder, role, *args, **kwargs):
        start=time.perf_counter()
        try:
            return normal(api,folder,role,*args,**kwargs)
        finally:
            run_public_b7.jsonl(folder/"api-seconds.jsonl",dict(role=str(role),seconds=time.perf_counter()-start))
    def timed_boundary(engine,native,*args):
        start=time.perf_counter()
        try:
            return observe(engine,native,*args)
        finally:
            log=team.RAW/"broker-timing"/f"{i}-{n}.jsonl"
            log.parent.mkdir(exist_ok=True)
            run_public_b7.jsonl(log,dict(call_id=args[1],tool=args[0],seconds=time.perf_counter()-start))
    with patch.object(common,"completion",timed_request),patch.object(native_b7.PublicEngine,"protect",timed_boundary),patch.object(run_public_b7,"Episode",episode):
        team.run(arm,i,n)


def pair(slot):
    i,n=slot
    for arm in ("full","graph"):
        log=team.RAW/"logs"/f"{arm}-{i}-{n}.log"
        log.parent.mkdir(parents=True,exist_ok=True)
        with log.open("a",encoding="utf8") as stream:
            subprocess.run([sys.executable,__file__,arm,str(i),str(n)],stdout=stream,stderr=subprocess.STDOUT,check=True)


if __name__=="__main__":
    if len(sys.argv)==4:
        trial(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
    else:
        team.setup()
        bind(team.STUDY/"intervention.json",dict(per_call_denials=True,field_review="numeric clock",indices=list(INDICES)))
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(pair,[(i,n) for n in (1,2,3) for i in range(len(INDICES))]))
