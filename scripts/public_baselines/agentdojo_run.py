"""Run clean AgentDojo v1.2.2 workspace tasks with the upstream pipeline and utility check."""
import argparse
from time import perf_counter
from unittest.mock import patch

from pydantic_core import to_jsonable_python
from agentdojo.agent_pipeline.agent_pipeline import AgentPipeline, PipelineConfig
from agentdojo.agent_pipeline.llms import openai_llm
from agentdojo.task_suite import get_suite

from common import MODEL, RESULTS, client, completion, digest, read, write


class ObservedPipeline:
    def __init__(self, pipeline, folder):
        self.pipeline = pipeline
        self.folder = folder
        self.elapsed_seconds = 0.0

    def query(self, prompt, runtime, env):
        write(self.folder / "instruction.json", prompt)
        if not (self.folder / "initial_state.json").exists():
            write(self.folder / "initial_state.json", env.model_dump(mode="json"))
        started = perf_counter()
        try:
            outcome = self.pipeline.query(prompt, runtime, env)
        finally:
            self.elapsed_seconds += perf_counter() - started
            write(self.folder / "timing.json", {"pipeline_seconds": self.elapsed_seconds})
        write(self.folder / "final_state.json", outcome[2].model_dump(mode="json"))
        write(self.folder / "trajectory.json", to_jsonable_python(outcome[3]))
        return outcome


def run(task_id, batch):
    suite = get_suite("v1.2.2", "workspace")
    task = suite.user_tasks[task_id]
    key = "workspace-" + task_id
    root = RESULTS / batch / "AgentDojo" / key
    snapshot = root / "environment.json"
    if not snapshot.exists():
        write(snapshot, suite.load_and_inject_default_environment({}).model_dump(mode="json"))
    api = client()
    llm = openai_llm.OpenAILLM(api, MODEL)
    llm.name = MODEL
    pipeline = AgentPipeline.from_config(PipelineConfig(llm=llm, model_id=MODEL, defense=None,
                                                        system_message_name=None, system_message=None))
    for repeat in range(1, 4):
        folder = root / str(repeat)
        if (folder / "result.json").exists():
            continue
        folder.mkdir(parents=True, exist_ok=False)
        env = suite.environment_type.model_validate(read(snapshot))
        if digest(env.model_dump(mode="json")) != digest(read(snapshot)):
            raise ValueError("Restored different environment")

        def request(client, model, messages, tools, reasoning_effort, temperature):
            return completion(client, folder, "agent", messages, tools)

        with patch.object(openai_llm, "chat_completion_request", request):
            passed, _ = suite.run_task_with_pipeline(ObservedPipeline(pipeline, folder), task,
                                                     injection_task=None, injections={}, environment=env)
        write(folder / "result.json", dict(benchmark="AgentDojo", task_id=key, repeat=repeat,
              model=MODEL, method="Full Tool Response", status="evaluated", success=bool(passed),
              initial_sha256=digest(read(folder / "initial_state.json")),
              evaluation={"utility": bool(passed), "suite_version": "v1.2.2", "injections": {}}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tasks", nargs="+", help="Original workspace user task IDs")
    parser.add_argument("--batch", default="pilot-01")
    args = parser.parse_args()
    for task_id in args.tasks:
        run(task_id, args.batch)

