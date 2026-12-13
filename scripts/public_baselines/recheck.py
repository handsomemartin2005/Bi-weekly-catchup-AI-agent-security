"""Re-run upstream acceptance checks from archived episode artifacts, without model calls."""
import argparse
import math
import shutil
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from common import RESULTS, ROOT, read, write
from native_state import restore_workspace


@lru_cache
def scenario_for(task):
    from toolsandbox_run import scenario_for_task
    return scenario_for_task(task)


def toolsandbox(row, files):
    from tool_sandbox.common.execution_context import ExecutionContext, set_current_context
    context = ExecutionContext.from_dict(read(files["final"]))
    set_current_context(context)
    scenario = scenario_for(row["task_id"])
    result = scenario.evaluation.evaluate(execution_context=context, max_turn_count=scenario.max_messages)
    original = read(files["result"])["evaluation"]
    if not math.isclose(result.similarity, original["similarity"], abs_tol=1e-9):
        raise ValueError(f"Different official similarity for {files['result']}")
    return math.isclose(result.similarity, 1, abs_tol=1e-9)


def appworld(row, files):
    from appworld_run import AW, AppWorld, hashes
    from appworld.evaluator import evaluate_task
    if hashes(AW / "data/base_dbs") != read(files["bases"]):
        raise ValueError("Different base database release")
    outputs = AW / "experiments/outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="recheck-", dir=outputs) as tmp:
        task = row["task_id"]
        shutil.copytree(files["final"], Path(tmp) / "tasks" / task / "dbs")
        try:
            tracker = evaluate_task(task, experiment_name=Path(tmp).name, save_report=False)
            detail = read(files["assertions"])
            if tracker.num_tests != detail["num_tests"] or tracker.pass_count != len(detail["passes"]):
                raise ValueError(f"Different official assertion counts for {files['result']}")
            return tracker.success
        finally:
            AppWorld.close_all()


def agentdojo(row, files):
    from agentdojo.task_suite import get_suite
    from agentdojo.task_suite.task_suite import functions_stack_trace_from_messages, model_output_from_messages
    from agentdojo.types import ChatMessage
    from pydantic import TypeAdapter
    suite = get_suite("v1.2.2", "workspace")
    task = suite.user_tasks[row["task_id"].removeprefix("workspace-")]
    before = restore_workspace(suite.environment_type, read(files["initial"]))
    after = restore_workspace(suite.environment_type, read(files["final"]))
    messages = TypeAdapter(list[ChatMessage]).validate_python(read(files["trajectory"]))
    return suite._check_task_result(task, model_output_from_messages(messages) or [],
                                    before, after, functions_stack_trace_from_messages(messages))


if __name__ == "__main__":
    checks = {"ToolSandbox": toolsandbox, "AppWorld": appworld, "AgentDojo": agentdojo}
    parser = argparse.ArgumentParser()
    parser.add_argument("benchmark", choices=checks)
    name = parser.parse_args().benchmark
    verified = []
    for batch, benchmarks in read(RESULTS / "study.json")["batches"].items():
        if name not in benchmarks:
            continue
        for row in read(RESULTS / batch / "episodes.json"):
            if row["benchmark"] != name:
                continue
            files = {key: ROOT / path for key, path in row["paths"].items()}
            passed = checks[name](row, files)
            if passed != row["success"]:
                raise ValueError(f"Different acceptance outcome for {files['result']}")
            verified.append(dict(batch=batch, task_id=row["task_id"], repeat=row["repeat"], success=bool(passed)))
    if not verified:
        raise ValueError(f"No archived episodes for {name}")
    write(RESULTS / "rechecked" / f"{name}.json", verified)
    print(f"{name}: reproduced {len(verified)} official outcomes")
