"""Isolated worker for native public benchmark continuations."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import time

from common import ROOT, read


def tool_trial(native, request):
    from tool_sandbox.common.execution_context import ExecutionContext
    from tool_sandbox.tools.contact import modify_contact
    from contact_branch import contact_trial
    from toolsandbox_run import scenario_for_task

    name = native["task_id"]
    context = ExecutionContext.from_dict(native["business_state"])
    context.interactive_console.locals["modify_contact"] = modify_contact
    if native.get("business_timestamp"):
        from toolsandbox_clock import install
        install(native["business_timestamp"])
    scenario = scenario_for_task(name)
    history = native["visible"] + [[native["tool"], native["arguments"], request["frame"]["payload"]]]
    if name!="update_contact_relationship_with_relationship_alt":
        from toolsandbox_suffix import trial
        return lambda seed:trial(context,scenario,native["instruction"],history,native["roles"],seed,
                                 request["profile"]["abstention_probability"])
    search = next(((args, value) for tool, args, value in reversed(history) if tool == "search_contacts"), None)
    query, rows = search or ({}, None)
    processed = [args.get("person_id") for tool, args, _ in history if tool == "modify_contact"]
    return lambda seed: contact_trial(context, scenario, native["instruction"], query, rows, seed,
                                      request["profile"]["abstention_probability"], processed=processed)


def workspace_trial(native, request):
    from agentdojo.functions_runtime import FunctionCall
    from agentdojo.task_suite import get_suite
    from native_state import restore_workspace
    from workspace_branch import trial

    suite = get_suite("v1.2.2", "workspace")
    original = restore_workspace(suite.environment_type, json.loads(native["initial"]))
    snapshot = json.loads(native["business_state"])
    task = suite.user_tasks[native["task_id"].removeprefix("workspace-")]
    if "model_input" in native:
        from agentdojo_model_branch import model_trial
        return model_trial(suite, task, original, snapshot, native, request)
    records = native["visible"] + [[native["tool"], native["arguments"], request["frame"]["payload"]]]
    trace = [FunctionCall(function=name, args=args) for name, args, _ in records]
    required = set(native["roles"])
    def future(tool, obj):
        if isinstance(obj, list):
            return [future(tool, item) for item in obj]
        if isinstance(obj, dict):
            return {k: v for k, v in obj.items() if k in required}
        return obj
    return lambda seed: trial(suite, task, original, snapshot, records, trace, seed,
                              request["profile"]["abstention_probability"], future)


def run(request):
    from agent_privacy.runtime.identity import implementation_hash
    from branch_protocol import version
    native = request["checkpoint"]["environment"]["native"]
    bench = native["benchmark"]
    if bench == "AppWorld":
        from appworld_branch_agent import appworld_trial
        evaluate = appworld_trial(native,request)
    else:
        evaluate = {"ToolSandbox": tool_trial, "AgentDojo": workspace_trial}[bench](native, request)
    model_branch = bench == "AgentDojo" and "model_input" in native

    def observe(seed):
        start = time.perf_counter()
        r = evaluate(seed)
        correct = r.get("official_utility", r.get("similarity") == 1)
        return dict(seed=seed, final_state_correct=correct, reported_complete=r["completed"],
            next_action_correct=None, continued=r["completed"], silent_wrong_state=r["completed"] and not correct,
            fabricated_value=None, fabricated_and_executed=None, request_more_count=0, recovery_privacy_cost=0,
            abstained=not r["completed"], status="COMPLETED" if r["completed"] else "INCONCLUSIVE",
            elapsed_ms=(time.perf_counter()-start)*1000, official=r,
            rng_policy="INDEPENDENT_MODEL_REQUESTS" if model_branch else "SEEDED_NATIVE_FIXED_AGENT")
    if model_branch:
        with ThreadPoolExecutor(max_workers=4) as pool:
            observations = list(pool.map(observe, request["seeds"]))
    else:
        observations = [observe(seed) for seed in request["seeds"]]
    return dict(isolated=True, worker_version=version(bench), implementation_hash=implementation_hash(),
                runs=observations)


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin))))
