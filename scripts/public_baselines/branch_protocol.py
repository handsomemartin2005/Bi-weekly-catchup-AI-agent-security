"""Identity of the native branch implementation across Python environments."""
from pathlib import Path
from common import digest


def version(benchmark):
    files = {"ToolSandbox": ["contact_branch.py","toolsandbox_suffix.py","toolsandbox_clock.py"], "AgentDojo":["workspace_branch.py","calendar_suffix.py","agentdojo_model_branch.py","field_plan_router.py","toolsandbox_offline_graph.py","toolsandbox_semantic.py"],
             "AppWorld":["appworld_branch_agent.py","appworld_contracts.py","appworld_broker_rpc.py","appworld_workflows.py",
                         "run_public_b7.py","branch_protocol.py"]}[benchmark]
    files += ["native_b7.py","native_trials.py","native_state.py","native_schemas.py"]
    return benchmark + "-" + digest({f:Path(__file__).with_name(f).read_text("utf8") for f in files})
