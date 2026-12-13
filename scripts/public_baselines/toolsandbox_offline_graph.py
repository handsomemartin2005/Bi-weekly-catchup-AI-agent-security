"""Fit field-plan cases from verified ToolSandbox runs and test retrieval offline."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

from common import ROOT, digest, read, write

sys.path.insert(0, str(ROOT))
from agent_privacy.graph.similarity import similarity


FORMAL = ROOT / "benchmarks/results/public-formal-60"
OUT = FORMAL.parent / "ts-offline-graph-01"
THRESHOLD = 0.90
# Store domain and constraint words only. Names, contact details, timestamps and
# the original instruction are not needed to reproduce the lookup.
VOCAB = set("""
add set make create change update modify delete remove find get search check show
tell send turn on off never not no only except without before after latest last
first oldest recent next upcoming today tomorrow yesterday week weekday day days
time date hour minute morning evening reminder remind reminders calendar contact
contacts friend relationship phone number name message messages text recipient
location city distance temperature weather minimum fahrenheit current holiday
thanksgiving timestamp cellular wifi battery milk
""".split())


def family(task):
    name = re.sub(r"_(alt|multiple_user_turn|insufficient_information)$", "", task)
    return name.replace("weekday_delta", "week_delta")


def shape(value):
    if isinstance(value, dict):
        return {key: shape(child) for key, child in sorted(value.items())}
    if isinstance(value, list):
        return [shape(child) for child in value]
    return type(value).__name__


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()] if path.exists() else []


@dataclass(frozen=True)
class Case:
    tool: str
    context: str
    intent: str
    plan: tuple
    eligible: bool


def example(decision, delivery, instruction, schema, arguments, previous):
    words = sorted(VOCAB.intersection(re.findall(r"[a-z]+", instruction.lower())))
    fields = {tuple(f["raw_path"]): f["kind"] for f in delivery["fields"]}
    # A row-specific release must not be learned as a positional rule.
    choices = defaultdict(set)
    for path in list(fields) + [tuple(p) for p in delivery["withheld_paths"]]:
        generalized = tuple("*" if isinstance(k, int) else k for k in path)
        choices[generalized].add(fields.get(path, "withhold"))
    uniform = all(len(kinds) == 1 for kinds in choices.values())
    plan = tuple(sorted((p, kind) for p, kinds in choices.items() for kind in kinds if kind != "withhold"))
    eligible = uniform and decision["frame"] is not None and bool(words)
    context = digest([schema, shape(arguments), shape(decision["raw"]), previous])
    return Case(decision["tool"], context, " ".join(words), plan, eligible)


def episode(task, repeat, *, source=None):
    base = FORMAL if source is None else source
    slot = base / str(task["index"]) / "broker" / str(repeat)
    result, verified = read(slot / "result.json"), read(slot / "verified.json")
    assert verified["result_digest"] == digest(result)
    assert result["task_id"] == task["task_id"] and result["initial_sha256"] == task["initial_sha256"]
    folder = ROOT / result["raw_directory"]
    decisions = {d["call_id"]: d for d in records(folder / "decisions.jsonl")}
    deliveries = {d["call_id"]: d for d in records(folder / "broker-disclosure.jsonl") if not d["recovery"]}
    cases, seen, schemas = [], set(), {}
    token_groups = defaultdict(Counter)
    for event in records(folder / "model_calls.jsonl"):
        if event["role"].lower() != "agent":
            continue
        req = event["request"]
        schemas.update({t["function"]["name"]: t["function"] for t in req.get("tools", [])})
        actions, instructions = {}, []
        for msg in req["messages"]:
            if msg["role"] == "user":
                content = msg["content"]
                instructions.append(content if isinstance(content, str) else " ".join(v["text"] for v in content))
            actions.update({c["id"]: c["function"] for c in msg.get("tool_calls") or []})
            uid = msg.get("tool_call_id")
            if uid not in deliveries or uid in seen:
                continue
            seen.add(uid)
            d = decisions[uid]
            cases.append(example(d, deliveries[uid], " ".join(instructions), schemas[d["tool"]],
                                 json.loads(actions[uid]["arguments"]), cases[-1].tool if cases else ""))
        response = event["response"]
        calls = response["choices"][0]["message"].get("tool_calls") or []
        last_id = req["messages"][-1].get("tool_call_id")
        if any(c["function"]["name"] == "broker_request_more" for c in calls):
            group = "asks_recovery"
        elif actions.get(last_id, {}).get("name") == "broker_request_more":
            group = "answers_after_recovery"
        else:
            group = "other_agent_calls"
        token_groups[group].update(calls=1, input=response["usage"]["prompt_tokens"],
                                   output=response["usage"]["completion_tokens"])
    if task["benchmark"] == "ToolSandbox":
        assert seen == decisions.keys() == deliveries.keys()
    else:
        assert seen == deliveries.keys() <= decisions.keys()
    disclosure, usage = verified["disclosure"], verified["usage"].get("agent", {})
    cost = (disclosure.get("sensitive_exact", 0),
            sum(disclosure.get(k, 0) for k in ("exact", "opaque_handle", "masked")),
            usage.get("input_tokens", 0) + usage.get("output_tokens", 0), repeat)
    return dict(task=task["task_id"], family=family(task["task_id"]), repeat=repeat,
                passed=result["success"], cost=cost, cases=cases,
                token_groups=token_groups)


class PlanGraph:
    def __init__(self):
        self.index = defaultdict(dict)
        self.best = {}

    @classmethod
    def from_snapshot(cls, policies):
        graph = cls()
        for policy in policies:
            plan = tuple((tuple(path), kind) for path, kind in policy["fields"])
            entries = graph.index[policy["tool"], policy["context"]].setdefault(policy["intent"], {})
            entries.setdefault(plan, set()).update(tuple(source) for source in policy["sources"])
        return graph

    def learn(self, runs):
        for run in runs:
            if not run["passed"]:
                continue
            for case in run["cases"]:
                if not case.eligible:
                    continue
                key = (run["task"], case.tool, case.context, case.intent)
                rank = run["cost"][:3]
                if key not in self.best or rank < self.best[key][0]:
                    self.best[key] = (rank, defaultdict(set))
                best_rank, plans = self.best[key]
                if rank == best_rank:
                    plans[case.plan].add(run["repeat"])
        self.index.clear()
        for (task, tool, context, intent), (_, plans) in self.best.items():
            entries = self.index[tool, context].setdefault(intent, {})
            for plan, repeats in plans.items():
                entries.setdefault(plan, set()).update((task, r) for r in repeats)

    def lookup(self, case):
        entries = self.index.get((case.tool, case.context), {})
        if not entries:
            return None, "no_compatible_context"
        plans = set()
        for intent, alternatives in entries.items():
            if similarity(case.intent, intent) > THRESHOLD:
                plans.update(alternatives)
        if len(plans) == 1:
            return plans.pop(), "match"
        return None, "conflicting_plans" if plans else "below_threshold"

    def dump(self):
        return [dict(tool=tool, context=context, intent=intent, fields=plan, sources=sorted(sources))
                for (tool, context), entries in sorted(self.index.items())
                for intent, plans in sorted(entries.items()) for plan, sources in sorted(plans.items())]


def evaluate(graph, runs):
    # lookup reads only the tool, context and intent; inspect the held-out
    # archived plan and eligibility only after the prediction has been made.
    counts = Counter(boundaries=0, hits=0, agreements=0, fallback=0, released_on_disagreement=0)
    for run in runs:
        for case in run["cases"]:
            counts["boundaries"] += 1
            prediction, reason = graph.lookup(case)
            if prediction is None:
                counts["fallback"] += 1
                counts[reason] += 1
            else:
                counts["hits"] += 1
                counts["hits_releasing_fields"] += bool(prediction)
                if case.eligible and prediction == case.plan:
                    counts["agreements"] += 1
                elif prediction:
                    counts["released_on_disagreement"] += 1
    return counts


def main():
    tasks = [t for t in read(FORMAL / "manifest.json")["tasks"] if t["benchmark"] == "ToolSandbox"]
    runs = [episode(task, rep) for task in tasks for rep in (1, 2, 3)]
    groups = sorted({r["family"] for r in runs})
    warm = PlanGraph()
    warm.learn([r for r in runs if r["repeat"] < 3])
    known = evaluate(warm, [r for r in runs if r["repeat"] == 3])
    held_out = Counter()
    folds = []
    for group in groups:
        test = [r for r in runs if r["family"] == group]
        frozen = PlanGraph()
        frozen.learn([r for r in runs if r["family"] != group])
        stats = evaluate(frozen, test)
        held_out.update(stats)
        folds.append(dict(family=group, held_out=dict(stats)))
    sequential = PlanGraph()
    rolling = Counter()
    by_repeat = []
    for repeat in (1, 2, 3):
        part = Counter()
        for run in runs:
            if run["repeat"] == repeat:
                part.update(evaluate(sequential, [run]))
                sequential.learn([run])
        by_repeat.append(dict(part))
        rolling.update(part)
    graph = PlanGraph()
    graph.learn(runs)
    assert graph.dump() == sequential.dump()
    payload = dict(benchmark="ToolSandbox", model="deepseek-v4-pro", threshold_strictly_above=THRESHOLD,
                   schema_adapter=digest(Path(__file__).with_name("native_schemas.py").read_text(encoding="utf8")),
                   policies=graph.dump())
    write(OUT / "graph.json", payload)
    token_groups = defaultdict(Counter)
    for task in tasks:
        for run in (r for r in runs if r["task"] == task["task_id"]):
            for group, cost in run["token_groups"].items():
                token_groups[group].update(cost)
            if run["passed"]:
                break
    stats = dict(episodes=len(runs), tasks=len(tasks), families=len(groups), policy_entries=len(payload["policies"]),
                 known_task=known, held_out_family=held_out, sequential_from_empty=rolling,
                 sequential_by_repeat=by_repeat, folds=folds, archived_agent_tokens_to_first_success=token_groups)
    write(OUT / "replay.json", stats)
    for key in ("known_task", "held_out_family", "sequential_from_empty"):
        print(key, stats[key])
    print("Saved", stats["policy_entries"], "policy entries from", stats["episodes"], "episodes")


if __name__ == "__main__":
    main()
