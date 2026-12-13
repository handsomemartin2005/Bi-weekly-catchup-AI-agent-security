"""Change only the graph similarity judge on two prior ToolSandbox workflows."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import common
import native_b7
import toolsandbox_transfer as transfer
import toolsandbox_offline_graph as offline
from run_public_b7 import jsonl
from toolsandbox_formal_graph import BASE, bind, normalize, retry_transport
from toolsandbox_role_comparison import MODELS, OUT, RAW, query

INDICES=(7,13)
SOURCE=BASE/"judge"


def trial(model,index,rep):
    retry_transport()
    row=common.read(SOURCE/"manifest.json")["tasks"][index]
    old_case=offline.example
    def canonical(decision, delivery, instruction, *args):
        return old_case(decision,delivery,normalize(instruction),*args)
    with patch.object(offline,"example",canonical),patch.object(transfer,"OUT",SOURCE):
        graph=transfer.learned_graph(row,rep)
    after=common.read(SOURCE/f"graph/{index-1}/broker/{rep}/graph-after.json")
    assert common.digest(graph.dump())==after["digest"]
    transfer.OUT,transfer.RAW=OUT/"similarity"/model,RAW/"similarity"/model
    spec=dict(common.read(SOURCE/"manifest.json"),active_indices=list(INDICES),similarity_judge=model)
    for root in (transfer.OUT,transfer.OUT/"graph"):
        bind(root/"manifest.json",spec)
    bind(transfer.OUT/"graph/rules.json",common.read(SOURCE/"graph/rules.json"))
    for name in ("result.json","verified.json"):
        path=f"full/{index}/full/{rep}/{name}"
        bind(transfer.OUT/path,common.read(SOURCE/path))
    old=common.completion
    def by_role(api,folder,role,messages,tools=None,**kwargs):
        if role!="judge":
            return old(api,folder,role,messages,tools,**kwargs)
        reply,record=query(model,dict(messages=messages,temperature=0,max_tokens=2048,tools=tools,**kwargs))
        jsonl(folder/"model_calls.jsonl",dict(role=role,**record))
        return reply
    protect=native_b7.PublicEngine.protect
    def normalized(engine,native,*args):
        return protect(engine,dict(native,instruction=normalize(native["instruction"])),*args)
    with patch.object(common,"completion",by_role),patch.object(native_b7.PublicEngine,"protect",normalized),patch.object(transfer,"learned_graph",return_value=graph):
        transfer.one("graph",index,rep)


def child(slot):
    m,i,n=slot
    log=RAW/"logs"/f"similarity-{m}-{i}-{n}.log"
    with log.open("a",encoding="utf8") as stream:
        return subprocess.run([sys.executable,__file__,m,str(i),str(n)],stdout=stream,stderr=subprocess.STDOUT).returncode


if __name__=="__main__":
    if len(sys.argv)==4:
        trial(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
    else:
        with ThreadPoolExecutor(max_workers=3) as pool:
            status=list(pool.map(child,[(m,i,n) for n in (1,2,3) for i in INDICES for m in MODELS[1:]]))
        sys.exit(int(any(status)))
