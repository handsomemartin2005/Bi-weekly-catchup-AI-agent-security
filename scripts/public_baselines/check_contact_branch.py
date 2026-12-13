"""Native positive and negative field-intervention controls at a frozen prefix."""
import json
from pathlib import Path

from broker_prefix import prefix
from common import ROOT, digest, read, write
from compare_run import OUT
from contact_branch import contact_trial
from public_controls import decode


def check(row, messages, tools):
    import toolsandbox_run as ts
    from tool_sandbox.common.execution_context import get_current_context

    context = get_current_context()
    names = [t["function"]["name"] for t in tools]
    assert "modify_contact" in names
    uid = messages[-1]["tool_call_id"]
    call = next(c for m in messages for c in m.get("tool_calls") or [] if c["id"] == uid)
    assert call["function"]["name"] == "search_contacts"
    query = json.loads(call["function"]["arguments"])
    records = decode(messages[-1]["content"], "ToolSandbox")
    instruction = next(m["content"] for m in reversed(messages) if m["role"] == "user")
    scenario = ts.TASKS[row["task_id"]](ts.ToolBackend.DEFAULT)[row["task_id"]]
    before = digest(context.to_dict(serialize_console=False))
    settings = read(ROOT / "configs/runtime.json")
    views = {"full": records, "ids_only": [{"person_id": r["person_id"]} for r in records],
             "without_ids": [{k: v for k, v in r.items() if k != "person_id"} for r in records]}
    output = {}
    for name, view in views.items():
        output[name] = [contact_trial(context, scenario, instruction, query, view, seed,
                                     settings["agent"]["abstention_probability"])
                        for seed in range(settings["sandbox"]["repetitions"])]
        assert digest(context.to_dict(serialize_console=False)) == before
    return output


if __name__ == "__main__":
    results = {}
    for rep in range(1, 4):
        prefix(0, rep, True, lambda *args: results.update({rep: check(*args)}))
    for rep, result in results.items():
        print(rep, {k: sum(r["passed"] for r in rows) for k, rows in result.items()})
    write(OUT / "native-branch-checks" / "ToolSandbox.json", results)
