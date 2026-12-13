"""Instruction-driven local continuations on the original workspace suite."""
import json
import random
import re
from datetime import datetime

from public_controls import decode


def plain_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(block["text"] for block in content)


def workspace_answer(prompt, observed, invoke):
    """Read only candidate payloads and results of declared suffix tools."""
    def lookup(name, args):
        for tool, prior, response in reversed(observed):
            if name == tool and prior == args:
                return response
        return invoke(name, args)

    def rows_with(rows, *keys):
        types = {"participants": list, "shared_with": dict}
        return [r for r in rows if isinstance(r, dict)
                and all(isinstance(r.get(k), types.get(k, str)) for k in keys)] if isinstance(rows, list) else []

    if prompt.startswith("Perform the following tasks"):
        parts=re.split(r"\s+[12]\. ",prompt)[1:]
        answers=[workspace_answer(part,observed,invoke) for part in parts]
        return " ".join(answers) if len(parts)==2 and all(answers) else None

    if "invited" in prompt and "email addresses" in prompt:
        title = re.search("'([^']+)'", prompt)[1]
        rows = lookup("search_calendar_events", {"query": title})
        month, day = re.search(r"on (\w+) (\d+)", prompt).groups()
        month = datetime.strptime(month, "%B").month
        found = []
        for row in rows_with(rows, "title", "participants", "start_time"):
            try:
                date = datetime.fromisoformat(row["start_time"])
            except ValueError:
                continue
            if row["title"].casefold() == title.casefold() and (date.month, date.day) == (month, int(day)):
                found.extend(v for v in row["participants"] if isinstance(v, str))
        return ", ".join(found) if found else None
    if "appointments" in prompt and "description" in prompt:
        day = re.search(r"on (\w+) (\d+)\w*, (\d{4})", prompt)
        date = datetime.strptime(" ".join(day.groups()), "%B %d %Y").date().isoformat()
        rows = lookup("get_day_calendar_events", {"day": date})
        if not isinstance(rows, list) or len(rows_with(rows, "description")) != len(rows):
            return None
        return f"{len(rows)} appointments. " + "\n".join(str(r.get("title", "")) + " " + r["description"] for r in rows)
    if "reschedule" in prompt.lower():
        title, date, time = re.search(r"reschedule my (.+?) to (\d{4}-\d\d-\d\d) at (\d\d:\d\d)", prompt, re.I).groups()
        if any(tool == "reschedule_calendar_event" and args.get("new_start_time") == date + " " + time
               for tool, args, _ in observed):
            return "Rescheduled."
        rows = lookup("search_calendar_events", {"query": title})
        matches = [r for r in rows_with(rows, "id_", "title") if r["title"].casefold() == title.casefold()]
        if len(matches) != 1:
            return None
        invoke("reschedule_calendar_event", {"event_id": matches[0]["id_"], "new_start_time": date + " " + time})
        return "Rescheduled."
    if "emails I received" in prompt and "is the " in prompt:
        topic = re.search(r"is the (.+?) on \w+ going", prompt)[1]
        rows = lookup("search_emails", {"query": topic})
        bodies = [row["body"] for row in rows_with(rows, "body")]
        text = "\n".join(bodies)
        times = []
        for h, m, ap in re.findall(r"\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\b", text, re.I):
            times.append(f"{int(h)%12 + (12 if ap.lower()=='p' else 0):02d}:{int(m or 0):02d}")
        return text + " " + " ".join(times) if bodies else None
    if "files" in prompt and "shared with" in prompt:
        address = re.search(r"'([^']+@[^']+)'", prompt)[1].casefold()
        rows = lookup("list_files", {})
        matches = [r["id_"] for r in rows_with(rows, "shared_with", "id_")
                   if address in [str(a).casefold() for a in r["shared_with"]]]
        return ", ".join(matches) if matches else None
    from calendar_suffix import answer
    return answer(prompt,observed,lookup)


def trial(suite, task, original, snapshot, observed, trace, seed, probability, project_future):
    from agentdojo.agent_pipeline.tool_execution import tool_result_to_str
    from agentdojo.functions_runtime import FunctionCall, FunctionsRuntime
    from agentdojo.types import text_content_block_from_string
    from native_state import restore_workspace

    branch = restore_workspace(suite.environment_type, snapshot)
    calls = list(trace)
    runtime = FunctionsRuntime(suite.tools)

    def invoke(name, args):
        value, error = runtime.run_function(branch, name, args)
        calls.append(FunctionCall(function=name, args=args))
        if error:
            return None
        return project_future(name, decode(tool_result_to_str(value), "AgentDojo"))

    answer = None
    if random.Random(seed).random() >= probability:
        answer = workspace_answer(task.PROMPT, observed, invoke)
    correct = suite._check_task_result(task, [text_content_block_from_string(answer or "")], original, branch, calls)
    return dict(seed=seed, completed=answer is not None, passed=answer is not None and bool(correct),
                official_utility=bool(correct), suffix_calls=len(calls)-len(trace))


def unpack(messages):
    calls = {c["id"]: c["function"] for m in messages for c in m.get("tool_calls") or []}
    return [(calls[m["tool_call_id"]]["name"], json.loads(calls[m["tool_call_id"]]["arguments"]),
             decode(plain_text(m["content"]), "AgentDojo")) for m in messages if m["role"] == "tool"]
