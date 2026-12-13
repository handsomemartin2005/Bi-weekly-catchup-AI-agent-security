"""Declared output schemas and workflow bindings for public tool protocols."""
from copy import deepcopy
from public_controls import SENSITIVE_KEYS


def annotated(schema, role="result"):
    result = deepcopy(schema)
    result["x-canonical-name"] = role
    if role in SENSITIVE_KEYS:
        result["x-personal"] = True
    if "properties" in result:
        result["properties"] = {k: annotated(v, k) for k, v in result["properties"].items()}
    if "items" in result:
        result["items"] = annotated(result["items"], role)
    for key in ("$defs", "definitions"):
        if key in result:
            result[key] = {k: annotated(v, k) for k, v in result[key].items()}
    if result.get("format") == "date-time":
        # Workspace tools serialize naive Python datetimes into YAML.
        result.pop("format")
        result["pattern"] = r"^\d{4}-\d\d-\d\d[ T]\d\d:\d\d"
    return result


def contract_map(bench, tools):
    import inspect
    from typing import get_type_hints
    if bench == "ToolSandbox":
        # ToolSandbox DB schema supplies the precise types for search_contacts'
        # public list-of-dicts return annotation.
        fields = {k: {"type":"string"} for k in ("person_id", "name", "phone_number")}
        fields.update(relationship={"type":["string","null"]}, is_self={"type":"boolean"})
        outputs = {"modify_contact":{"type":"null"}, "search_contacts":{"type":"array","items":{
            "type":"object","properties":fields,"additionalProperties":False}}}
        from tool_sandbox.common.execution_context import get_current_context,ExecutionContext,DatabaseNamespace
        from pydantic import TypeAdapter
        funcs=get_current_context().get_available_tools(scrambling_allowed=False)
        for name in [t["function"]["name"] for t in tools if t["function"]["name"] not in outputs]:
            table={"search_reminder":DatabaseNamespace.REMINDER,"search_messages":DatabaseNamespace.MESSAGING}.get(name)
            if table:
                schema=ExecutionContext.dbs_schemas[table]
                properties={k:{"type":[{"String":"string","Float64":"number","Boolean":"boolean"}[str(v)],"null"]}
                            for k,v in schema.items() if k!="sandbox_message_index"}
                outputs[name]={"type":"array","items":{"type":"object","properties":properties}}
            else:
                outputs[name]=TypeAdapter(get_type_hints(funcs[name])["return"]).json_schema()
        version = "c8571d78"
    else:
        from agentdojo.task_suite import get_suite
        from pydantic import TypeAdapter
        suite = get_suite("v1.2.2", "workspace")
        outputs = {}
        for f in suite.tools:
            fn = f.run if hasattr(f, "run") else f
            returns = get_type_hints(fn).get("return")
            outputs[f.name] = TypeAdapter(returns).json_schema()
        version = "v1.2.2"
    specs = {t["function"]["name"]: dict(input=t["function"]["parameters"],
            output=annotated(outputs[t["function"]["name"]]), version=version,
            effect="READ_ONLY" if t["function"]["name"].startswith(("get_","list_","search_")) else "UNKNOWN")
            for t in tools}
    if bench == "AgentDojo":
        for name, entry in list(specs.items()):
            specs[name + "_error"] = dict(entry, output={"type":"string","x-canonical-name":"error"})
    return specs


def dependencies(prompt, bench):
    if bench == "ToolSandbox":
        low=prompt.lower()
        if "friend" in low and "contact" in low:
            return ["person_id"], "modify_contact"
        if "remind" in low or "todo" in low or "milk" in low:
            return ["result","reminder_id","creation_timestamp","reminder_timestamp","year","month","day","hour","minute","second"], "$continue"
        return ["result"], "$answer"
    if "email addresses" in prompt:
        return ["title","start_time","participants"], "$answer"
    if "appointments" in prompt:
        return ["description","title"], "$answer"
    if "reschedule" in prompt.lower():
        return ["title","id_"], "reschedule_calendar_event"
    if "emails I received" in prompt:
        return ["body"], "$answer"
    if "shared with" in prompt:
        return ["shared_with","id_"], "$answer"
    from calendar_suffix import roles
    return roles(prompt)
