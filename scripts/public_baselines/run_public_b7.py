"""Resume a frozen public model prefix and mediate every subsequent tool result."""
import argparse
import copy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from openai.types.chat import ChatCompletion

from common import MODEL, ROOT, client, completion, digest, read, write
from compare_run import OUT, run_aw, run_dojo, run_ts
from native_schemas import contract_map, dependencies
from public_controls import Boundary, decode
from workspace_branch import plain_text

PREFIX_ROOT=ROOT/"benchmarks/results/private/broker-prefix-01"
RUN_ROOT=ROOT/"benchmarks/results/private/native-b7-01"


RECOVERY = {"type": "function", "function": {"name": "broker_request_more",
    "description": "Request exact fields from the most recent tool response using the field IDs in its catalog.",
    "parameters": {"type": "object", "properties": {"field_ids": {"type": "array","items":{"type":"string"}}},
                   "required":["field_ids"],"additionalProperties":False}}}


def jsonl(path, record):
    with path.open("a", encoding="utf8") as f:
        print(json.dumps(record, ensure_ascii=False), file=f)


class Episode:
    def __init__(self, row, repeat, folder, source):
        self.row, self.repeat, self.folder = row, repeat, folder
        self.bench = row["benchmark"]
        self.prefix = [json.loads(l) for l in (source / "model_calls.jsonl").read_text("utf8").splitlines()]
        self.check = read(source / "checkpoint.json")
        self.position = 0
        self.engine = None
        self.visible = {}
        self.denials_by_call = {}
        self.latest = None
        self.recoveries = []
        self.denial = None
        self.counter = Boundary(self.bench, "full", folder, read(OUT / "rules.json"))

    def handle_denial(self, exc, native, raw, uid):
        return None, exc.code.value

    def snapshot(self):
        if self.bench == "AppWorld":
            from appworld_run import hashes
            state_id = self.world.save_state("boundary-" + str(len(self.visible)))
            path = Path(self.world.output_checkpoints_directory) / state_id
            return dict(path=str(path), hashes=hashes(path), available=self.available)
        if self.bench == "ToolSandbox":
            from tool_sandbox.common.execution_context import get_current_context
            return get_current_context().to_dict(serialize_console=False)
        return self.env.model_dump(mode="json")

    def transform(self, messages, tools):
        from agent_privacy.common.errors import PrivacyError
        prompt = next(plain_text(m["content"]) for m in reversed(messages) if m["role"] == "user")
        if self.engine is None:
            if digest([self.prefix[-1]["role"], messages, tools]) != self.check["first_tool_input_digest"]:
                raise ValueError("Frozen prefix mismatch")
            if self.bench == "AppWorld":
                from appworld_broker_rpc import BrokerClient
                self.engine = BrokerClient(self.folder)
            else:
                from native_b7 import PublicEngine
                self.engine = PublicEngine(self.bench, contract_map(self.bench,tools))
        if self.bench == "AppWorld":
            from appworld_contracts import ROLES
            roles, target = ROLES, "supervisor__complete_task"
            self.available = [t["function"]["name"] for t in tools]
        else:
            if self.bench == "ToolSandbox" and getattr(self, "use_full_instruction", False):
                prompt = " ".join(plain_text(m["content"]) for m in messages if m["role"] == "user")
            roles, target = dependencies(prompt,self.bench)
        args = {k: {"source":"ROLE","key":k} for k in roles}
        task = dict(task_id=self.row["task_id"], user_goal=prompt, synthetic_only=True, completion=[],
                    task_version="public-native-v1", steps=[dict(tool=target,arguments=args,guards=[])])
        calls = {c["id"]: c["function"] for m in messages for c in m.get("tool_calls") or []}
        out = []
        history = []
        for m in messages:
            if m["role"] != "tool":
                out.append(m)
                continue
            uid = m["tool_call_id"]
            fn = calls[uid]
            name, arguments = fn["name"], json.loads(fn["arguments"])
            if uid not in self.visible:
                raw = decode(plain_text(m["content"]), self.bench)
                native = dict(benchmark=self.bench, task_id=self.row["task_id"], instruction=prompt,
                              visible=copy.deepcopy(history), tool=name, arguments=arguments,
                              business_state=self.snapshot(), step=len(history), roles=roles)
                if self.bench=="ToolSandbox" and os.environ.get("TS_BUSINESS_TIMESTAMP"):
                    native["business_timestamp"]=int(os.environ["TS_BUSINESS_TIMESTAMP"])
                    native["instruction"]=" ".join(plain_text(v["content"]) for v in messages if v["role"]=="user")
                if self.bench == "AgentDojo":
                    native["initial"] = read(ROOT / self.row["paths"]["initial"])
                    if os.environ.get("AGENTDOJO_M9_MODEL"):
                        native["model_input"] = dict(messages=copy.deepcopy(out), tools=tools,
                                                     boundary=dict(m, content=None),
                                                     content_blocks=isinstance(m["content"], list))
                    # Canonical hashing sorts JSON object keys. Native tools use
                    # insertion order for the email, file and event collections.
                    for key in ("initial", "business_state"):
                        native[key] = json.dumps(native[key], ensure_ascii=False)
                try:
                    if self.denial and not getattr(self, "per_call_denials", False):
                        frame = None
                    else:
                        error_result = self.bench == "AgentDojo" and isinstance(m["content"],str)
                        if error_result:
                            raw = m["content"]
                        frame = self.engine.protect(native,name + "_error" if error_result else name,uid,raw,task)
                        self.denial = None
                except PrivacyError as exc:
                    frame, self.denial = self.handle_denial(exc, native, raw, uid)
                self.denials_by_call[uid] = self.denial
                self.visible[uid] = frame
                self.latest = frame if frame and not frame.get("external_review") else None
                jsonl(self.folder / "decisions.jsonl", dict(call_id=uid, tool=name, raw=raw, frame=frame,
                                                           denial=self.denial))
            frame = self.visible[uid]
            content = {k:frame[k] for k in ("payload","catalog")} if frame else {"error":self.denials_by_call[uid]}
            history.append([name,arguments,frame["payload"] if frame else None])
            encoded = json.dumps(content, ensure_ascii=False)
            out.append(dict(m,content=[{"type":"text","text":encoded}] if isinstance(m["content"],list) else encoded))
        return out

    def __call__(self, api, folder, role, messages, tools):
        from agent_privacy.common.errors import PrivacyError
        if self.position < len(self.prefix):
            event = self.prefix[self.position]
            req = event["request"]
            if (str(role),messages,tools or None) != (event["role"],req["messages"],req.get("tools")):
                raise ValueError("Frozen initial request mismatch")
            self.position += 1
            jsonl(folder / "model_calls.jsonl",event)
            return ChatCompletion(**event["response"])
        if str(role).lower() != "agent":
            return completion(api,folder,role,messages,tools)
        out = self.transform(messages,tools)
        # Replay the model-visible recovery dialogue in subsequent histories.
        for index, pair in reversed(self.recoveries):
            out[index:index] = pair
        enabled = [*tools, RECOVERY] if self.latest and not self.denial else tools
        while True:
            reply = completion(api,folder,role,out,enabled)
            message = reply.choices[0].message
            requests = [c for c in message.tool_calls or [] if c.function.name=="broker_request_more"]
            if not requests:
                return reply
            if len(requests) != len(message.tool_calls):
                raise ValueError("Mixed native and recovery calls")
            answers = [message.model_dump(include={"role","content","tool_calls"},exclude_none=True)]
            for c in requests:
                try:
                    ids = json.loads(c.function.arguments)["field_ids"]
                    self.latest = self.engine.recover(self.latest,ids)
                    response = {k:self.latest[k] for k in ("payload","catalog")}
                except (PrivacyError,KeyError,TypeError,ValueError) as exc:
                    response = {"error":getattr(getattr(exc,"code",None),"value","INVALID_RECOVERY")}
                answers.append(dict(role="tool",tool_call_id=c.id,content=json.dumps(response)))
            self.recoveries.append((len(messages),answers))
            out.extend(answers)
            if len(self.recoveries)>=self.engine.runtime["budgets"]["max_requests"]:
                enabled = tools


def run(index,repeat):
    from contextlib import ExitStack
    from unittest.mock import patch
    row = read(OUT / "manifest.json")["tasks"][index]
    source = PREFIX_ROOT / str(index) / str(repeat)
    folder = RUN_ROOT / str(index) / str(repeat)
    result = OUT / str(index) / "broker" / str(repeat) / "result.json"
    if result.exists():
        return
    folder.mkdir(parents=True,exist_ok=True)
    # Never append a diagnostic attempt to a different official episode.
    from uuid import uuid4
    folder = folder / uuid4().hex[:8]
    folder.mkdir()
    episode = Episode(row,repeat,folder,source)
    with ExitStack() as stack:
        if row["benchmark"] == "AppWorld":
            import appworld_run as aw
            rollout = aw.rollout
            def observed_rollout(world, *args):
                episode.world = world
                return rollout(world, *args)
            stack.enter_context(patch.object(aw, "rollout", observed_rollout))
        if row["benchmark"] == "AgentDojo":
            from agentdojo_run import ObservedPipeline
            original = ObservedPipeline.query
            def query(pipeline,prompt,runtime,env):
                episode.env = env
                return original(pipeline,prompt,runtime,env)
            stack.enter_context(patch.object(ObservedPipeline,"query",query))
        try:
            ok, detail = {"ToolSandbox":run_ts,"AgentDojo":run_dojo,"AppWorld":run_aw}[row["benchmark"]](row,folder,client(),episode)
            engine = episode.engine
            write(result, dict(task_id=row["task_id"], benchmark=row["benchmark"], initial_sha256=row["initial_sha256"],
                               model=MODEL, repeat=repeat,method="broker",status="evaluated",success=bool(ok),
                               evaluation=detail,raw_directory=folder.relative_to(ROOT).as_posix(),
                               trials=engine.evaluator.trials_by_role if engine else {"EXPLORATION":0,"CONFIRMATION":0},
                               **({"sandbox_field_routes": dict(engine.evaluator.process.field_routes)}
                                  if engine and row["benchmark"] == "AgentDojo" and os.environ.get("AGENTDOJO_M9_MODEL") else {}),
                               prefix_directory=source.relative_to(ROOT).as_posix(),denial=episode.denial,
                               recovery_requests=sum(len(items)-1 for _,items in episode.recoveries)))
        finally:
            if episode.engine:
                episode.engine.close()


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("index",type=int)
    p.add_argument("repeat",type=int,choices=(1,2,3))
    args=p.parse_args()
    run(args.index,args.repeat)
