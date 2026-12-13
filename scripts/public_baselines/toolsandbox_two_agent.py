"""Paired ToolSandbox pilot with separate reader and executor API contexts."""
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import common
import compare_run
import toolsandbox_transfer as transfer
from common import ROOT, digest, read, write
from run_public_b7 import jsonl
from toolsandbox_formal_graph import BASE, SEED, bind, normalize, retry_transport
from workspace_branch import plain_text

STUDY = BASE.parent / "ts-two-agent-01"
RAW = BASE.parent / "private/tsa01"
INDICES = (8, 5, 11)


def setup():
    spec = read(BASE / "lookup/manifest.json")
    tasks = [dict(spec["tasks"][j], index=i, formal_index=j) for i,j in enumerate(INDICES)]
    config = dict(spec, tasks=tasks, arm="lookup", semantic_judge=False,
                  graph_policy="fixed pre-study graph", reader="summarize one tool reply",
                  executor="choose actions using handoffs")
    bind(STUDY / "seed-graph.json", read(SEED))
    for dest in (STUDY, STUDY/"full", STUDY/"graph"):
        bind(dest/"manifest.json", config)
        bind(dest/"rules.json", read(BASE/"full/rules.json"))


def handoff_completion(api_call, *, coordinator=False):
    cached = {}
    def team(api, folder, role, messages, tools=None, **kwargs):
        if str(role).lower() != "agent" or not any(m["role"]=="tool" for m in messages):
            return api_call(api, folder, role, messages, tools, **kwargs)
        task = [plain_text(m["content"]) for m in messages if m["role"]=="user"]
        names = {c["id"]:c["function"]["name"] for m in messages for c in m.get("tool_calls") or []}
        out = []
        for m in messages:
            if m["role"] != "tool":
                out.append(m)
                continue
            uid = m["tool_call_id"]
            key = (str(folder), uid)
            if key not in cached:
                prompt = [dict(role="system",content="Read one tool reply for the task executor. Return a concise factual handoff. Preserve the exact numbers, IDs, names or recovery field IDs the executor needs. Report errors verbatim. Do not invent data or take actions."),
                          dict(role="user",content=json.dumps(dict(goal=task, tool=names[uid], reply=m["content"]),ensure_ascii=False))]
                dest = folder/"reader"
                dest.mkdir(exist_ok=True)
                note = api_call(api,dest,"reader",prompt).choices[0].message.content or ""
                handoff = dict(uid=uid,tool=names[uid],view=m["content"],note=note)
                if coordinator:
                    plan_prompt = [
                        dict(role="system", content="Coordinate the next step for the executor. Use the reader's findings and the user's goal to decide what the executor should do or clarify. Include only the exact facts and recovery IDs needed for that step. Do not call tools or claim that an action has occurred."),
                        dict(role="user", content=json.dumps(dict(goal=task, tool=names[uid], findings=note), ensure_ascii=False)),
                    ]
                    dest = folder/"coordinator"
                    dest.mkdir(exist_ok=True)
                    note = api_call(api,dest,"coordinator",plan_prompt).choices[0].message.content or ""
                    handoff["instruction"] = note
                cached[key] = (digest(m["content"]),note)
                jsonl(folder/"handoffs.jsonl",handoff)
            fingerprint,note = cached[key]
            assert digest(m["content"])==fingerprint
            content = ("Coordinator handoff: " if coordinator else "Reader handoff: ")+note
            out.append(dict(m,content=[dict(type="text",text=content)] if isinstance(m["content"],list) else content))
        dest = folder/"executor"
        dest.mkdir(exist_ok=True)
        reply = api_call(api,dest,"executor",out,tools,**kwargs)
        # The native adapter needs the pre-handoff boundary for checkpoint verification.
        # Actual wire inputs after this boundary live in reader/ and executor/.
        jsonl(folder/"model_calls.jsonl",dict(role=role,request=dict(model=common.MODEL,messages=messages,tools=tools),
              response=reply.model_dump(),record_type="internal_boundary"))
        return reply

    return team


def run(arm, idx, rep, *, coordinator=False, api=None):
    import native_b7
    transfer.OUT, transfer.RAW = STUDY, RAW
    retry_transport()
    api_call = common.completion
    native_run = compare_run.run_ts

    def timed_native(row, folder, client, hook):
        first = None
        def boundary(api, path, role, messages, tools):
            nonlocal first
            if first is None and str(role).lower()=="agent" and any(m["role"]=="tool" for m in messages):
                first = time.perf_counter()
            return hook(api, path, role, messages, tools)
        try:
            return native_run(row, folder, client, boundary)
        finally:
            write(folder/"wall.json", dict(from_first_tool_seconds=time.perf_counter()-first if first is not None else 0))

    team = handoff_completion(api_call, coordinator=coordinator)

    protect = native_b7.PublicEngine.protect
    worker = native_b7.NativeProcess.request
    def timed_worker(process, request):
        start = time.perf_counter()
        try:
            return worker(process, request)
        finally:
            jsonl(RAW/"timings"/f"{idx}-{rep}.jsonl",dict(seconds=time.perf_counter()-start,
                  seeds=len(request["seeds"])))
    (RAW/"timings").mkdir(parents=True,exist_ok=True)
    def shared(engine, native, *args):
        return protect(engine,dict(native,instruction=normalize(native["instruction"])),*args)
    load_graph = transfer.learned_graph
    with patch.object(common,"completion",team), patch.object(compare_run,"completion",team), patch.object(
        compare_run,"run_ts",timed_native), patch.object(native_b7.NativeProcess,"request",timed_worker), patch.object(native_b7.PublicEngine,"protect",shared), patch.object(
        transfer,"learned_graph",lambda row,repeat:load_graph(dict(row,index=0),1)):
        transfer.one(arm,idx,rep,api=api)


def pair(slot):
    idx,rep = slot
    for arm in ("full","graph"):
        log = RAW/"logs"/f"{arm}-{idx}-{rep}.log"
        log.parent.mkdir(parents=True,exist_ok=True)
        with log.open("a",encoding="utf8") as stream:
            subprocess.run([sys.executable,__file__,arm,str(idx),str(rep)],stdout=stream,stderr=subprocess.STDOUT,check=True)


if __name__=="__main__":
    if len(sys.argv)>1:
        run(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
    else:
        setup()
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(pair,[(i,n) for n in (1,2,3) for i in range(len(INDICES))]))
