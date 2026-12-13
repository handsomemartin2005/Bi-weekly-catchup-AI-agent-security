"""Shared graph lookup and field selection for native tool returns."""
import json

from toolsandbox_offline_graph import example


def project_fields(raw, paths, path=()):
    """Rebuild only selected leaves, keeping each list row's field association."""
    if path in paths:
        return raw
    children = {p[len(path)] for p in paths if len(p) > len(path) and p[:len(path)] == path}
    if isinstance(raw, dict):
        return {key: project_fields(value, paths, (*path, key))
                for key, value in raw.items() if key in children}
    if isinstance(raw, list):
        return [project_fields(value, paths, (*path, index))
                for index, value in enumerate(raw) if index in children]
    return None


def propose_fields(graph, instruction, tool, raw, schema_for_tool, arguments, prev, options,
                   api, folder, completion, *, semantic_judge, option_format, judge_plan=None):
    named_options = option_format in ("indexed-v2", "function-v3")
    structured = option_format == "function-v3"
    case = example({"tool":tool,"raw":raw,"frame":{}}, {"fields":[],"withheld_paths":[]},
                   instruction,schema_for_tool,arguments,prev)
    plan, reason = graph.lookup(case)
    if plan is None and semantic_judge:
        from toolsandbox_semantic import judge
        if judge_plan is None:
            plan, reason = judge(graph, case, reason, instruction, api, folder, completion)
        else:
            plan, reason = judge_plan(graph, case, reason, instruction, api, folder, completion, options)
    bad_reply = False
    if plan is None:
        folder = folder/"backup"
        folder.mkdir(exist_ok=True)
        prompt = dict(instruction=instruction,tool=tool,previous_tool=prev,
                      field_paths=[list(p) for p in options])
        messages = [dict(role="system",content="Select the minimum exact fields needed by the agent to continue the user's task. The field_paths list is zero-indexed. [] as a path denotes the scalar result. Reply only with a JSON object with key fields containing a list of integer indices. To withhold everything use an empty list."),
                    dict(role="user",content=json.dumps(prompt,ensure_ascii=False))]
        if named_options:
            prompt.pop("field_paths")
            prompt["options"] = [dict(index=i, path=list(p) if p else "$",
                meaning="field" if p else "the value returned by the tool") for i,p in enumerate(options)]
            prompt["tool_description"] = schema_for_tool.get("description", "")
            messages = [dict(role="system", content="Choose which returned values the agent needs for the next step of the instruction. The agent cannot see a withheld value. Select by integer index. A scalar tool result is a selectable value at path $. To release option 0 reply with {\"fields\":[0]}. To release no value reply with {\"fields\":[]}. Respond only with JSON."),
                        dict(role="user", content=json.dumps(prompt, ensure_ascii=False))]
        if structured:
            schema = {"type":"object", "properties":{"fields":{"type":"array",
                "items":{"type":"integer"}}}, "required":["fields"], "additionalProperties":False}
            selector = {"type":"function", "function":{"name":"select_fields",
                "description":"Record indices of values needed by the task agent.", "parameters":schema}}
            messages[0]["content"] = ("You select fields for another agent. The user message contains a task description and a list of available return values. "
                "Submit the minimum needed indices using select_fields. The index for a scalar result at $ is 0.")
            answer = completion(api, folder, "backup", messages, [selector],
                tool_choice={"type":"function","function":{"name":"select_fields"}})
        else:
            answer = completion(api,folder,"backup",messages)
        try:
            message = answer.choices[0].message
            body = message.content or ""
            if structured:
                calls = message.tool_calls or []
                if len(calls) != 1 or calls[0].function.name != "select_fields":
                    raise ValueError("Missing field selection call")
                body = calls[0].function.arguments
            selected = json.loads(body)["fields"]
            if not isinstance(selected,list) or not all(type(i) is int and 0<=i<len(options) for i in selected):
                raise ValueError("Invalid field indices")
            plan = tuple((options[i],"exact") for i in sorted(set(selected)))
        except (ValueError,KeyError,TypeError):
            bad_reply = True
            plan = ()
    route = dict(tool=tool, reason=reason, invalid_backup=bad_reply,
                 plan=plan, context=case.context, intent=case.intent)
    return {path for path, kind in plan if kind == "exact"}, route
