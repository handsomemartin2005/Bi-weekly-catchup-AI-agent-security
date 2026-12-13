"""Check the provider transcript and count first-delivered native scalar values."""
import json
import re
from collections import Counter, defaultdict
from common import ROOT, read, write
from compare_run import OUT
from compare_summary import recheck
from public_controls import Boundary


def lines(path):
    if path.exists():
        for line in path.read_text(encoding="utf8").splitlines():
            yield json.loads(line)


def scalars(value, path=(), *, include_empty=False):
    if include_empty and isinstance(value,(list,dict)) and not value:
        yield path, value
        return
    if isinstance(value, dict):
        for key, child in value.items():
            yield from scalars(child, (*path,key), include_empty=include_empty)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from scalars(child, (*path,i), include_empty=include_empty)
    else:
        yield path, value


def identify(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False)


def inspect(run, *, index, history=False):
    raw = ROOT/run["raw_directory"]
    decisions = {d["call_id"]:d for d in lines(raw/"decisions.jsonl")}
    seen = {}
    deliveries = []
    counts = Counter()
    usage = defaultdict(Counter)
    calls = list(lines(raw/"model_calls.jsonl"))
    signed = {}
    names = {}
    latest = None
    boundary = Boundary(run["benchmark"],"full",raw,read(OUT/"rules.json"))
    for call in calls:
        role = call["role"].lower()
        u = call["response"]["usage"]
        usage[role].update(calls=1,input_tokens=u["prompt_tokens"],output_tokens=u["completion_tokens"])
        if role != "agent":
            continue
        for msg in call["request"]["messages"]:
            for action in msg.get("tool_calls") or []:
                names[action["id"]] = action["function"]["name"]
            if msg["role"] != "tool":
                continue
            uid = msg["tool_call_id"]
            content = msg["content"]
            if uid in seen:
                if seen[uid] != content:
                    raise ValueError("Changed model-visible tool message in repeated history")
                continue
            seen[uid] = content
            view = json.loads(content[0]["text"] if isinstance(content,list) else content)
            if isinstance(content,list) and len(content)!=1:
                raise ValueError("Unexpected multi-block response")
            recovery = names[uid] == "broker_request_more"
            if not recovery:
                latest = uid
            d = decisions[latest]
            frame = d["frame"]
            if not recovery:
                expected = {k:frame[k] for k in ("payload","catalog")} if frame else {"error":d["denial"]}
                if expected != view:
                    raise ValueError("Recorded B7 decision differs from actual provider input")
            records = []
            boundary.project(d["raw"], d["tool"], [], "", records)
            visible = []
            available = set(range(len(records)))
            if "payload" in view:
                # Null represents an empty projection when no source leaf was released.
                payload = view["payload"]
                candidates = list(scalars(payload)) if payload is not None or frame and frame["fields"] else []
                handles = {e["value"]["handle"]: e["role"] for e in (frame or {}).get("fields", [])
                           if e["kind"] == "OPAQUE_HANDLE"}
                if frame and not recovery:
                    attested = Counter(identify(val) for entry in frame["fields"] for _,val in scalars(entry["value"]))
                    if attested != Counter(identify(val) for _,val in candidates):
                        raise ValueError("Attested scalar multiset differs from transmitted payload")
                    if any(e["kind"] not in ("EXACT", "OPAQUE_HANDLE") for e in frame["fields"]):
                        raise ValueError("Transformed release requires its source-path accounting")
                for path, val in candidates:
                    if path and path[-1] == "handle" and isinstance(val, str) and (
                        val in handles or recovery and re.fullmatch(r"h_[A-Za-z0-9_-]{43}", val)
                    ):
                        source_path = path[:-1]
                        source = next((i for i in available if records[i]["path"] == list(source_path)), None)
                        role = next((k for k in reversed(source_path) if isinstance(k, str)), "result")
                        if source is None or (val in handles and role != handles[val]):
                            raise ValueError("Unable to bind opaque handle to native source")
                        a, b = d["raw"], payload
                        for k in source_path:
                            if isinstance(k, int) and len(a) != len(b):
                                raise ValueError("Ambiguous compressed array for opaque handle")
                            a, b = a[k], b[k]
                        available.remove(source)
                        visible.append(dict(output_path=path, raw_path=source_path, sensitive=records[source]["sensitive"],
                                            kind="opaque_handle", delivered=val))
                        continue
                    role_key = next((k for k in reversed(path) if isinstance(k,str)),None)
                    possible = [i for i in sorted(available) if identify(records[i]["raw"])==identify(val)
                                and next((k for k in reversed(records[i]["path"]) if isinstance(k,str)),None)==role_key]
                    direct = next((i for i in possible if records[i]["path"]==list(path)),None)
                    if not possible or len({records[i]["sensitive"] for i in possible}) != 1:
                        raise ValueError("Ambiguous source classification")
                    chosen = direct if direct is not None else possible[0]
                    available.remove(chosen)
                    visible.append(dict(output_path=path, raw_path=records[chosen]["path"],
                                        sensitive=records[chosen]["sensitive"],kind="exact",delivered=val))
                counts["catalog_entries"] += len(view.get("catalog",[]))
            counts.update(tool_responses=int(not recovery),exact=sum(v["kind"]=="exact" for v in visible),
                          opaque_handle=sum(v["kind"]=="opaque_handle" for v in visible),
                          withheld=len(available) if not recovery else 0,
                          sensitive_exact=sum(v["sensitive"] and v["kind"]=="exact" for v in visible))
            deliveries.append(dict(call_id=uid,original_call_id=latest,tool=d["tool"],recovery=recovery,
                                   fields=visible,withheld_paths=[records[i]["path"] for i in sorted(available)]))
    if set(decisions) != {uid for uid in seen if names[uid]!="broker_request_more"}:
        raise ValueError("Unmatched tool boundary")
    prefixdir = (ROOT/run["prefix_directory"] if "prefix_directory" in run else
                 ROOT/"benchmarks/results/private/broker-prefix-01"/str(index)/str(run["repeat"]))
    prefix = list(lines(prefixdir/"model_calls.jsonl"))
    if prefix != calls[:len(prefix)]:
        raise ValueError("Archived provider prefix mismatch")
    path = raw/"broker-disclosure.jsonl"
    with path.open("w",encoding="utf8") as log:
        for row in deliveries:
            print(json.dumps(row,ensure_ascii=False),file=log)
    return dict(disclosure=dict(counts),usage=usage,verified_model_requests=len(calls),
                prefix_replayed_calls=len(prefix),prefix_digest=read(prefixdir/"checkpoint.json")["first_tool_input_digest"])


def verify(bench):
    rows = [r for r in read(OUT/"manifest.json")["tasks"] if r["benchmark"]==bench]
    audit=[]
    for row in rows:
        for rep in (1,2,3):
            dest = OUT/str(row["index"])/"broker"/str(rep)/"result.json"
            if not dest.exists():
                continue
            run=read(dest)
            if run["initial_sha256"] != row["initial_sha256"] or row["task_id"]!=run["task_id"]:
                raise ValueError("Unpaired allocation")
            verified = recheck(row,run)
            if bool(verified)!=run["success"]:
                raise ValueError("Independent official evaluation differs")
            run.update(inspect(run,index=row["index"]),official_rechecked=True)
            write(dest,run)
            audit.append(dict(index=row["index"],repeat=rep,success=bool(verified),raw_directory=run["raw_directory"]))
    write(OUT/"rechecked"/("broker-"+bench+".json"),audit)


if __name__=="__main__":
    import sys
    verify(sys.argv[1])
