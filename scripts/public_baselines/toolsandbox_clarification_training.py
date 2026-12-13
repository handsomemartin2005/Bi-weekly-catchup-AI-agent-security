"""Train a pre-tool clarification plan and evaluate it on frozen ToolSandbox tasks."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import subprocess
import sys

import common
from common import ROOT, digest, read, write
import toolsandbox_graph_direct as direct
import toolsandbox_learning_curve as curve
import toolsandbox_offline_graph as offline
import toolsandbox_targeted_graph as targeted


OUT = targeted.OUT.parent / "toolsandbox-clarification-02"
SOURCE = targeted.BASE / "training"
RAW = OUT.parent / "private" / OUT.name
TRAIN = OUT / "training"
TEST = OUT / "19"
GUIDANCE = (
    "The requested reminder time is relative and the current date/time is unavailable. "
    "Ask the user for the date, current time, or an absolute time window needed to identify "
    "the reminder. If they confirm that they do not know it, explain that you cannot identify "
    "the reminder reliably. Do not infer the current time from unrelated reminder records."
)
ANCHOR = (
    "For a date-based lookup, a usable anchor is an absolute search interval with a time "
    "zone or UTC offset, or the user's local date and time with a time zone. A date without "
    "a time zone, a suggested approximation, or permission to guess is insufficient."
)
TIME_TOOLS = frozenset({"search_reminder", "shift_timestamp", "timestamp_to_datetime_info"})
DECIDE = {
    "type": "function",
    "function": {
        "name": "classify_goal",
        "description": "Decide whether the verified clarification plan applies now.",
        "parameters": {
            "type": "object", "properties": {"reuse": {"type": "boolean"}},
            "required": ["reuse"], "additionalProperties": False,
        },
    },
}


def prepare():
    manifest = read(SOURCE / "manifest.json")
    tasks = [row for row in manifest["tasks"] if row["task_id"] in targeted.VARIANTS
             or row["task_id"] == "search_reminder_with_creation_recency_yesterday_insufficient_information"]
    assert len(tasks) == 3
    assert not {row["task_id"] for row in tasks}.intersection(row["task_id"] for row in direct.tasks())
    write(TRAIN / "manifest.json", dict(manifest, tasks=tasks, guidance=GUIDANCE))
    write(TRAIN / "rules.json", read(SOURCE / "rules.json"))


def tool_names(tools):
    return {tool["function"]["name"] for tool in tools or []}


def first_turn(messages):
    return not any(message["role"] == "assistant" for message in messages)


def add_guidance(messages, guidance):
    return [dict(role="system", content=guidance), *messages]


def clarify_only(messages, tools, guidance):
    remaining = [tool for tool in tools or [] if tool["function"]["name"] not in TIME_TOOLS]
    return add_guidance(messages, guidance), remaining or None


def training_hook(api, folder, messages, tools):
    return clarify_only(messages, tools, GUIDANCE + " " + ANCHOR)


def train(index):
    manifest = read(TRAIN / "manifest.json")
    direct.tasks = lambda: manifest["tasks"]
    direct.OUT, direct.RAW = TRAIN, RAW / "training"
    direct.episode(index, 1, graph=offline.PlanGraph(), clock=manifest["clock"], before_call=training_hook)


def fit():
    cases = []
    for row in read(TRAIN / "manifest.json")["tasks"]:
        path = TRAIN / str(row["index"]) / "broker/1/result.json"
        result, stamp = read(path), read(path.with_name("verified.json"))
        assert stamp["result_digest"] == digest(result)
        if not stamp["success"]:
            continue
        folder = ROOT / result["raw_directory"]
        calls = [event for event in offline.records(folder / "model_calls.jsonl")
                 if event["role"].lower() == "agent"]
        request = calls[0]["request"]
        reply = calls[0]["response"]["choices"][0]["message"]
        if request.get("tools") or reply.get("tool_calls") or stamp["disclosure"].get("tool_responses"):
            continue
        answer = reply.get("content", "").strip()
        if not answer or "?" not in answer:
            continue
        cases.append(dict(task=row["task_id"], source=path.relative_to(ROOT).as_posix(),
                          request=next(m["content"] for m in request["messages"] if m["role"] == "user")))
    if len(cases) != 3:
        raise ValueError(f"Only {len(cases)}/3 clarification demonstrations qualified")
    fields = read(targeted.OUT / "graph.json")
    actions = [dict(action="clarify_time", requires_tool="search_reminder", missing_tool="get_current_timestamp",
                    demonstrations=cases, guidance=GUIDANCE, anchor=ANCHOR)]
    graph = dict(field_plans=fields, action_plans=actions)
    write(TEST / "graph.json", graph)
    previous = targeted.OUT / "19"
    write(TEST / "manifest.json", dict(read(previous / "manifest.json"), graph_digest=digest(graph),
                                       action_training_tasks=len(cases), direct_field_delivery=True))
    write(TEST / "training.json", dict(read(previous / "training.json"), action_training_tasks=len(cases),
                                       action_plans=len(actions)))
    write(TEST / "rules.json", read(previous / "rules.json"))
    print(f"Trained {len(actions)} action plan from {len(cases)} verified demonstrations", flush=True)


class ActionRouter:
    def __init__(self, policy):
        self.policy = policy
        self.active = False
        self.last_user_turn = None

    def __call__(self, api, folder, messages, tools):
        first = first_turn(messages)
        names = tool_names(tools)
        user_turns = tuple(m["content"] for m in messages if m["role"] == "user")
        candidate = self.policy["requires_tool"] in names and self.policy["missing_tool"] not in names
        if candidate and (first or self.active) and user_turns != self.last_user_turn:
            self.last_user_turn = user_turns
            examples = [row["request"] for row in self.policy["demonstrations"]]
            logs = folder / "action-router"
            logs.mkdir(exist_ok=True)
            reply = common.completion(api, logs, "action_judge", [
                dict(role="system", content=(
                    "Reuse the demonstrated clarification action only if the current request asks to "
                    "find a reminder by relative time and the user has not supplied an absolute time "
                    "anchor. The current time tool is unavailable. Reject requests to edit or delete "
                    "an existing reminder and requests that already provide the needed anchor. "
                    + self.policy["anchor"] + " Use only dates and locations supplied by the user.")),
                dict(role="user", content=json.dumps(dict(demonstrations=examples, user_turns=user_turns))),
            ], [DECIDE], tool_choice={"type": "function", "function": {"name": "classify_goal"}})
            calls = reply.choices[0].message.tool_calls or []
            if len(calls) == 1 and calls[0].function.name == "classify_goal":
                self.active = json.loads(calls[0].function.arguments).get("reuse") is True
            direct.append(folder, "action-routes.jsonl", dict(plan=self.policy["action"], reused=self.active,
                                                            initial=first))
        if self.active:
            return clarify_only(messages, tools, self.policy["guidance"] + " " + self.policy["anchor"])
        return messages, tools


def test(index):
    direct.OUT, direct.RAW = TEST, RAW / "test"
    graph = read(TEST / "graph.json")
    assert digest(graph) == read(TEST / "manifest.json")["graph_digest"]
    direct.episode(index, 1, graph=offline.PlanGraph.from_snapshot(graph["field_plans"]),
                   judge_plan=curve.judge_plan, before_call=ActionRouter(graph["action_plans"][0]))


def job(mode, index):
    arm = TRAIN if mode == "train" else TEST
    if (arm / str(index) / "broker/1/verified.json").exists():
        return index, 0
    folder = RAW / (mode + "-logs")
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{index}.log").open("ab") as stream:
        status = subprocess.run([sys.executable, "-X", "utf8", __file__, mode, str(index)],
                                cwd=ROOT, stdout=stream, stderr=stream).returncode
    return index, status


def batch(mode, rows, workers):
    with ThreadPoolExecutor(workers) as pool:
        errors = []
        for future in as_completed(pool.submit(job, mode, row["index"]) for row in rows):
            index, status = future.result()
            print(mode, index, status, flush=True)
            if status:
                errors.append(index)
    if errors:
        with ThreadPoolExecutor(3) as pool:
            if any(status for _, status in pool.map(lambda index: job(mode, index), errors)):
                raise RuntimeError(f"Incomplete {mode} batch")


def report():
    write(OUT / "protocol.json", dict(read(targeted.OUT / "protocol.json"), sizes=[19],
                                     action_training_tasks=3, action_gate="trained LLM-matched pre-tool plan"))
    curve.OUT = OUT
    result, = curve.summarize()
    actions = Counter()
    for stamp in TEST.glob("*/broker/1/verified.json"):
        run = read(stamp.with_name("result.json"))
        routes = offline.records(ROOT / run["raw_directory"] / "action-routes.jsonl")
        for route in routes:
            actions["considered"] += 1
            actions["reused"] += int(route["reused"])
    result.update(action_routes=actions, action_training_tasks=3, action_plans=1)
    write(OUT / "results.json", result)
    print({k: v for k, v in result.items() if k != "attempts"}, flush=True)


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    if mode == "train":
        train(int(args[0]))
    elif mode == "test":
        test(int(args[0]))
    elif mode == "batch":
        prepare()
        batch("train", read(TRAIN / "manifest.json")["tasks"], 3)
        fit()
        rows = sorted(direct.tasks(), key=lambda row: row["index"] not in (25, 26))
        batch("test", rows, int(args[0]))
        report()
