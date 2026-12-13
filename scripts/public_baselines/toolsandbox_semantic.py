"""Ask the model whether a historical field plan applies to the current goal."""
import json

from common import digest


def judge(graph, case, reason, instruction, api, folder, completion, *, options=None):
    if options is None and reason != "below_threshold":
        return None, reason
    choices = []
    plans = []
    scopes = [(case.context, graph.index.get((case.tool, case.context), {}))]
    if options is not None:
        scopes.extend((context, intents) for (tool, context), intents in sorted(graph.index.items())
                      if tool == case.tool and context != case.context)
    seen = set()
    for context, intents in scopes:
        for intent, variants in sorted(intents.items()):
            for plan, sources in sorted(variants.items()):
                if any(kind != "exact" or (options is not None and path not in options)
                       for path, kind in plan):
                    continue
                goals = sorted({task.split("::")[-1] for task, _ in sources})
                signature = (intent, plan, tuple(goals))
                if signature in seen:
                    continue
                seen.add(signature)
                entry = dict(words=intent, prior_tasks=goals, fields=[p for p, _ in plan])
                if options is not None:
                    entry["same_context"] = context == case.context
                choices.append(entry)
                plans.append(plan)
    if not choices:
        return None, "no_compatible_context"
    schema = dict(type="object", properties=dict(index={"type":"integer"}, confidence={"type":"number"}),
                  required=["index","confidence"], additionalProperties=False)
    fn = dict(type="function", function=dict(name="match_goal", description="Select a reusable goal and plan.",
                                              parameters=schema))
    query = dict(instruction=instruction, tool=case.tool, candidates=choices)
    context_instruction = "The tool and structural context already match."
    if options is not None:
        query["available_field_paths"] = [list(path) for path in options]
        context_instruction = ("The tool name matches. same_context indicates an exact structural match. "
                               "For other candidates, require clear evidence that their field plans still apply. "
                               "A prior plan with no fields is reusable only if the task can proceed without any value from this response.")
    messages = [dict(role="system", content=f"Compare the current user goal with the previous tasks. {context_instruction} Require the same intended operation, constraints and field needs for this step. If unclear, incompatible, or several equally plausible candidates require different fields, return index -1. Otherwise return a zero-based candidate index and confidence from 0 to 1. Use match_goal."),
                dict(role="user", content=json.dumps(query, ensure_ascii=False))]
    dest = folder / "judge"
    dest.mkdir(parents=True, exist_ok=True)
    reply = completion(api, dest, "judge", messages, [fn], tool_choice=dict(type="function",function=dict(name="match_goal")))
    calls = reply.choices[0].message.tool_calls or []
    result = "judge_invalid"
    chosen = None
    if len(calls) == 1 and calls[0].function.name == "match_goal":
        try:
            vote = json.loads(calls[0].function.arguments)
            i, score = vote["index"], vote["confidence"]
            if type(i) is int and type(score) in (int,float) and 0 <= score <= 1 and -1 <= i < len(plans):
                result = "judge_abstained"
                if i >= 0 and score > 0.90:
                    chosen, result = plans[i], "semantic_match"
        except (KeyError, TypeError, ValueError):
            pass
    with (dest / "votes.jsonl").open("a", encoding="utf8") as stream:
        print(json.dumps(dict(query_digest=digest(query), outcome=result, plan=chosen)), file=stream)
    return chosen, result
