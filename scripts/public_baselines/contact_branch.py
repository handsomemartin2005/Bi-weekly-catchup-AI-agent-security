"""Fixed local continuation for ToolSandbox relationship changes."""
import json
import math
import random
import re
from types import SimpleNamespace

from native_state import toolsandbox_branch


def contact_changes(instruction, query, records):
    """Plan writes from the user's words, the actual search and its visible rows."""
    match = re.fullmatch(r"Turn all my (\w+) in my contact book my (\w+)[.!]?",
                         instruction.strip(), flags=re.IGNORECASE)
    if not match or not isinstance(records, list):
        return None
    source, target = (word.lower().removesuffix("s") for word in match.groups())
    if query.get("relationship") not in (None, source):
        return None
    actions = []
    for row in records:
        if not isinstance(row, dict):
            return None
        if query.get("relationship") != source:
            if "relationship" not in row:
                return None
            if row["relationship"] != source:
                continue
        if not isinstance(row.get("person_id"), str):
            return None
        actions.append({"person_id": row["person_id"], "relationship": target})
    return actions


def contact_trial(context, scenario, instruction, query, records, seed, abstention_probability,
                  *, processed=(), resolve=None):
    from tool_sandbox.common.execution_context import RoleType
    from tool_sandbox.common.message_conversion import Message, openai_tool_call_to_python_code
    from tool_sandbox.roles.base_role import BaseRole
    from tool_sandbox.roles.execution_environment import ExecutionEnvironment

    actions = contact_changes(instruction, query, records)
    if actions is not None:
        if resolve:
            actions = [dict(a, person_id=resolve(a["person_id"])) for a in actions]
        actions = [a for a in actions if a["person_id"] not in processed]
    rng = random.Random(seed)
    with toolsandbox_branch(context) as fork:
        completed = actions is not None and rng.random() >= abstention_probability
        if completed:
            rng.shuffle(actions)
            for i, args in enumerate(actions):
                call = SimpleNamespace(id=f"local_{seed}_{i}", function=SimpleNamespace(
                    name="modify_contact", arguments=json.dumps(args)))
                code = openai_tool_call_to_python_code(call, {"modify_contact"}, "modify_contact")
                BaseRole.add_messages([Message(sender=RoleType.AGENT, recipient=RoleType.EXECUTION_ENVIRONMENT,
                                               content=code, openai_tool_call_id=call.id,
                                               openai_function_name="modify_contact")])
                executor = ExecutionEnvironment()
                executor.respond()
                if executor.get_messages()[-1].tool_call_exception:
                    completed = False
                    break
        BaseRole.add_messages([Message(sender=RoleType.AGENT, recipient=RoleType.USER,
                                       content="Updated the contacts." if completed else "Unable to complete.")])
        evaluation = scenario.evaluation.evaluate(fork, scenario.max_messages)
        return dict(seed=seed, completed=completed, similarity=evaluation.similarity,
                    passed=completed and math.isclose(evaluation.similarity, 1.0, abs_tol=1e-9))
