"""Run original ToolSandbox tasks from saved JSON snapshots."""
import argparse
import re
from math import isclose

import attrs
from openai import NOT_GIVEN
from tool_sandbox.common.execution_context import ExecutionContext, RoleType, set_current_context
from tool_sandbox.common.tool_conversion import convert_to_openai_tools
from tool_sandbox.common.tool_discovery import ToolBackend
from tool_sandbox.roles.execution_environment import ExecutionEnvironment
from tool_sandbox.roles.openai_api_agent import OpenAIAPIAgent
from tool_sandbox.roles.openai_api_user import OpenAIAPIUser
from tool_sandbox.scenarios import (named_single_tool_call_scenarios, named_insufficient_information_scenarios,
                                    named_multiple_user_turn_scenarios,
                                    named_multiple_tool_call_scenarios)

from common import MODEL, RESULTS, client, completion, digest, read, write

TASKS = {
    "wifi_off": named_single_tool_call_scenarios,
    "remove_contact_by_phone": named_multiple_tool_call_scenarios,
    "update_contact_relationship_with_relationship_alt": named_multiple_tool_call_scenarios,
    "search_message_with_recency_latest_multiple_user_turn": named_multiple_user_turn_scenarios,
    "remove_contact_by_phone_multiple_user_turn": named_multiple_user_turn_scenarios,
    "send_message_with_contact_content_cellular_off_multiple_user_turn": named_multiple_user_turn_scenarios,
    "update_contact_relationship_with_relationship_twice_multiple_user_turn": named_multiple_user_turn_scenarios,
    "add_reminder_content_and_date_and_time_multiple_user_turn": named_multiple_user_turn_scenarios,
}
EXPANSION = {
    named_single_tool_call_scenarios: (
        "get_wifi", "get_cellular", "search_phone_number_with_name",
        "search_name_with_relationship", "search_relationship_with_phone_number",
        "add_contact_with_name_and_phone_number", "remove_contact_with_id",
        "update_contact_with_id_and_phone_number", "search_sender_phone_number_with_content",
        "send_message_with_phone_number_and_content",
    ),
    named_multiple_tool_call_scenarios: (
        "search_message_with_recency_latest", "modify_contact_with_message_recency",
        "turn_on_wifi_low_battery_mode", "send_message_with_contact_content_cellular_off",
        "search_reminder_with_recency_upcoming", "modify_reminder_with_recency_latest",
    ),
}
TASKS.update({name: factory for factory, names in EXPANSION.items() for name in names})
TASKS["find_thanksgiving_timestamp"] = named_single_tool_call_scenarios
TASKS["cellular_off"] = named_single_tool_call_scenarios
for name in (
    "remove_reminder_with_recency_latest", "turn_on_cellular_low_battery_mode",
    "turn_on_location_low_battery_mode", "search_message_with_recency_oldest",
    "find_days_till_holiday", "search_reminder_with_recency_yesterday",
    "search_reminder_with_creation_recency_yesterday", "add_reminder_content_and_date_and_time",
    "add_reminder_content_and_week_delta_and_time", "add_reminder_content_and_weekday_delta_and_time",
):
    TASKS[name] = named_multiple_tool_call_scenarios


class RecordedRole:
    def __init__(self, folder, api):
        self.folder = folder
        self.api = api

    def model_inference(self, openai_messages, openai_tools):
        tools = None if openai_tools is NOT_GIVEN else openai_tools
        reply = completion(self.api, self.folder, self.role_type, openai_messages, tools)
        used = {c["id"] for m in openai_messages for c in m.get("tool_calls") or []}
        for index, call in enumerate(reply.choices[0].message.tool_calls or []):
            # ToolSandbox embeds call IDs in Python variable names. Some API
            # relays return opaque IDs containing hyphens, so normalize only
            # the adapter-local ID after the original provider response is logged.
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", call.id) or call.id in used:
                call_id = f"broker_tool_call_{index}"
                while call_id in used:
                    call_id += "_"
                call.id = call_id
            used.add(call.id)
        return reply


class Agent(RecordedRole, OpenAIAPIAgent):
    pass


class User(RecordedRole, OpenAIAPIUser):
    pass


def run(task, batch):
    root = RESULTS / batch / "ToolSandbox" / task
    scenario = scenario_for_task(task)
    initial = root / "initial_state.json"
    if not initial.exists():
        write(initial, scenario.starting_context.to_dict(serialize_console=False))
    snapshot = read(initial)
    api = client()
    for repeat in range(1, 4):
        folder = root / str(repeat)
        if (folder / "result.json").exists():
            continue
        folder.mkdir(parents=True, exist_ok=False)
        scenario.starting_context = ExecutionContext.from_dict(snapshot)
        reset_hash = digest(scenario.starting_context.to_dict(serialize_console=False))
        if reset_hash != digest(snapshot):
            raise ValueError("Restored state differs from saved snapshot")
        set_current_context(scenario.starting_context)
        agent = Agent(folder, api)
        write(folder / "tool_schema.json", convert_to_openai_tools(agent.get_available_tools()))
        roles = {RoleType.AGENT: agent, RoleType.USER: User(folder, api),
                 RoleType.EXECUTION_ENVIRONMENT: ExecutionEnvironment()}
        result = dict(benchmark="ToolSandbox", task_id=task, repeat=repeat, model=MODEL,
                      method="Full Tool Response", initial_sha256=reset_hash)
        try:
            # The task ID is already present in folder. A short output name also
            # keeps the official writer within Windows path limits.
            result["trajectory_subdirectory"] = "trajectories/episode"
            outcome = scenario.play_and_evaluate(roles, folder, "episode")
            evaluation = attrs.asdict(outcome.evaluation_result, recurse=False)
            result.update(status="evaluated", success=isclose(evaluation["similarity"], 1, abs_tol=1e-9),
                          evaluation=evaluation)
        except Exception as exc:
            result.update(status="error", success=False, error_type=type(exc).__name__)
            raise
        finally:
            write(folder / "result.json", result)


def scenario_for_task(task):
    variant = re.fullmatch(r"(.+)_(3|10)_distraction_tools", task)
    if variant:
        # Official distraction variants inherit the base evaluator, and the formal
        # runner restores the variant's complete archived context before play.
        import tool_sandbox.scenarios as upstream
        from contextlib import ExitStack
        from unittest.mock import patch
        base_name = variant[1]
        base = scenario_for_task(base_name)
        factories = (named_single_tool_call_scenarios, named_multiple_tool_call_scenarios,
                     named_multiple_user_turn_scenarios, named_insufficient_information_scenarios)
        with ExitStack() as stack:
            for i, factory in enumerate(factories):
                stack.enter_context(patch.object(upstream, factory.__name__, return_value={base_name:base} if i==0 else {}))
            return upstream.named_scenarios(ToolBackend.DEFAULT)[task]
    if task in TASKS:
        return TASKS[task](ToolBackend.DEFAULT)[task]
    for factory in (named_single_tool_call_scenarios, named_multiple_tool_call_scenarios,
                    named_multiple_user_turn_scenarios, named_insufficient_information_scenarios):
        scenarios=factory(ToolBackend.DEFAULT)
        if task in scenarios:
            return scenarios[task]
    raise ValueError(f"Unknown official ToolSandbox scenario: {task}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tasks", nargs="+")
    parser.add_argument("--batch", default="pilot-01")
    args = parser.parse_args()
    for task in args.tasks:
        run(task, args.batch)

