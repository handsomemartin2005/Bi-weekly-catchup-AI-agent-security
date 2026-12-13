"""Run the AgentDojo continuation with the same model as the task Agent."""
from copy import deepcopy
from collections import Counter
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from openai import OpenAI

from b7_accounting import scalars
from common import ROOT, read
from field_plan_router import project_fields, propose_fields
from native_state import restore_workspace
from public_controls import decode
from toolsandbox_offline_graph import PlanGraph, VOCAB


def tool_message(message, content, *, blocks):
    encoded = json.dumps(content, ensure_ascii=False)
    text = [{"type": "text", "text": encoded}] if blocks else encoded
    return {**message, "content": text}


def model_trial(suite, task, original, snapshot, native, request):
    from agentdojo.agent_pipeline.tool_execution import tool_result_to_str
    from agentdojo.functions_runtime import FunctionCall, FunctionsRuntime
    from agentdojo.types import text_content_block_from_string

    model = os.environ["AGENTDOJO_M9_MODEL"]
    endpoint = read(ROOT / "benchmarks/results/common-nine-comparison-01" / model / "manifest.json")["url"]
    api = OpenAI(api_key=os.environ["GPT_API"].strip(), base_url=endpoint, timeout=45, max_retries=2)

    inputs = native["model_input"]
    boundary = inputs["boundary"]
    frame = request["frame"]
    prefix = deepcopy(inputs["messages"])
    # Preserve the original history and retain only tool calls with visible replies.
    answered = {message["tool_call_id"] for message in prefix if message["role"] == "tool"}
    answered.add(boundary["tool_call_id"])
    for message in prefix:
        if message.get("tool_calls"):
            message["tool_calls"] = [call for call in message["tool_calls"] if call["id"] in answered]
    projected = {key: frame[key] for key in ("payload", "catalog")}
    prefix.append(tool_message(boundary, projected, blocks=inputs["content_blocks"]))
    calls = [FunctionCall(function=name, args=args) for name, args, _ in native["visible"]]
    calls.append(FunctionCall(function=native["tool"], args=native["arguments"]))
    config = inputs["field_plans"]
    graph = PlanGraph.from_snapshot(config["policies"])
    VOCAB.update(config["vocabulary"])
    schemas = {tool["function"]["name"]: tool["function"] for tool in inputs["tools"]}

    def run(seed):
        with TemporaryDirectory(prefix="agentdojo-m9-") as folder:
            return continue_task(seed, Path(folder))

    def continue_task(seed, folder):
        environment = restore_workspace(suite.environment_type, snapshot)
        runtime = FunctionsRuntime(suite.tools)
        messages, trace = deepcopy(prefix), list(calls)
        tokens = {"input": 0, "output": 0}
        routes = Counter()
        previous = native["tool"]

        def complete(api, folder, role, messages, tools=None, *, tool_choice=None):
            result = api.chat.completions.create(model=model, messages=messages, tools=tools,
                                                   tool_choice=tool_choice, temperature=0, max_tokens=2048)
            if result.model != model:
                raise RuntimeError("Unexpected AgentDojo sandbox field-selection model")
            routes[role] += 1
            if result.usage:
                tokens["input"] += result.usage.prompt_tokens
                tokens["output"] += result.usage.completion_tokens
            return result
        answer = None
        steps = 0
        for steps in range(1, request["settings"]["max_steps"] + 1):
            reply = api.chat.completions.create(model=model, messages=messages, tools=inputs["tools"],
                                                temperature=0, max_tokens=2048)
            if reply.model != model:
                raise RuntimeError("Unexpected AgentDojo sandbox model")
            if reply.usage:
                tokens["input"] += reply.usage.prompt_tokens
                tokens["output"] += reply.usage.completion_tokens
            message = reply.choices[0].message
            actions = message.tool_calls or []
            if not actions:
                answer = message.content
                break
            messages.append(dict(role="assistant", content=message.content,
                                 tool_calls=[action.model_dump(exclude_none=True) for action in actions]))
            for action in actions:
                name = action.function.name
                try:
                    args = json.loads(action.function.arguments)
                except ValueError:
                    args = None
                result = {"error": "Tool call could not be executed"}
                if isinstance(args, dict):
                    value, error = runtime.run_function(environment, name, args)
                    trace.append(FunctionCall(function=name, args=args))
                    if not error:
                        raw = decode(tool_result_to_str(value), "AgentDojo")
                        paths = {path: tuple("*" if isinstance(key, int) else key for key in path)
                                 for path, _ in scalars(raw, include_empty=True)}
                        selected, route = propose_fields(
                            graph, native["instruction"], name, raw, schemas[name], args, previous,
                            sorted(set(paths.values())), api, folder, complete,
                            semantic_judge=config["semantic_judge"], option_format=config["option_format"])
                        routes[route["reason"]] += 1
                        result = {"payload": project_fields(raw, {path for path, key in paths.items() if key in selected}),
                                  "catalog": []}
                previous = name
                messages.append(tool_message(dict(role="tool", name=name, tool_call_id=action.id),
                                             result, blocks=inputs["content_blocks"]))
        completed = bool(answer and answer.strip())
        correct = suite._check_task_result(task, [text_content_block_from_string(answer or "")],
                                           original, environment, trace)
        return dict(seed=seed, completed=completed, passed=completed and bool(correct),
                    official_utility=bool(correct), suffix_calls=len(trace) - len(calls),
                    model=model, model_calls=steps, tokens=tokens, field_routes=dict(routes))

    return run
