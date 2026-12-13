"""Use the protected workflow optimizer, evidence authority and disclosure ledger."""
import json
import os
from pathlib import Path
import subprocess
from collections import Counter
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from agent_privacy.runtime.support import wire, versions, fingerprint
from agent_privacy.sandbox.evaluation import SandboxEvaluator
from agent_privacy.schemas.models import BehaviorContract, RequestMoreRequest, ToolIdentity
from agent_privacy.tool_contracts.contracts import ToolSpec
from agent_privacy.workflow.engine import WorkflowEngine
from agent_privacy.workflow.kernel import agent_state, ingest
from common import ROOT, digest, read


from branch_protocol import version


class NativeProcess:
    def __init__(self, benchmark):
        self.benchmark = benchmark
        self.calls = 0
        self.field_routes = Counter()

    def request(self, request):
        env_name = {"ToolSandbox": "ts", "AgentDojo": "dojo", "AppWorld": "aw"}[self.benchmark]
        python = ROOT / ".uv-cache/public-bench" / (env_name + "-env/Scripts/python.exe")
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TMP", "TEMP") if k in os.environ}
        env.update(APPDATA=env["TEMP"], USERPROFILE=env["TEMP"], PYTHONPATH=str(ROOT), PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", POLARS_MAX_THREADS="2")
        if self.benchmark == "AgentDojo" and os.environ.get("AGENTDOJO_M9_MODEL"):
            env["AGENTDOJO_M9_MODEL"] = os.environ["AGENTDOJO_M9_MODEL"]
            env["GPT_API"] = os.environ["GPT_API"]
        body = wire(request)
        if len(body) > request["settings"]["max_request_bytes"]:
            raise ValueError("Native worker input exceeds configured bound")
        self.calls += 1
        run = subprocess.run([str(python), str(Path(__file__).with_name("native_trials.py"))],
                             env=env, input=body, capture_output=True, cwd=ROOT,
                             timeout=getattr(self, "worker_wait_seconds", request["settings"]["timeout_seconds"]))
        if run.returncode:
            raise RuntimeError("Native branch worker failed: " + run.stderr.decode(errors="replace")[-1600:])
        if len(run.stdout) > request["settings"]["max_output_bytes"]:
            raise ValueError("Native worker output exceeds configured bound")
        result = json.loads(run.stdout)
        for trial in result.get("runs", []):
            self.field_routes.update(trial.get("official", {}).get("field_routes", {}))
        return result


class PublicEngine(WorkflowEngine):
    def __init__(self, benchmark, schemas):
        self.benchmark = benchmark
        self.schemas = schemas
        super().__init__(ROOT)
        self.mission = uuid4()
        self.specs = self._specs(self.mission)
        self.state = agent_state(0)
        ev = self.evaluator
        ev.worker_version = version(benchmark)
        ev.evidence_scope = "NATIVE_BENCHMARK_BRANCH"
        ev.execution_reason = "NATIVE_BENCHMARK_REPLAY"
        ev.process = NativeProcess(benchmark)
        self.config["study_options"] = {"native_branch": ev.worker_version}
        if benchmark == "AgentDojo" and os.environ.get("AGENTDOJO_M9_MODEL"):
            if os.environ["AGENTDOJO_M9_MODEL"] != "gpt-6-sol":
                raise ValueError("Unsupported AgentDojo sandbox model")
            self.runtime["sandbox"]["timeout_seconds"] = 360
            ev.settings["timeout_seconds"] = 360
            self.config["study_options"]["sandbox_agent"] = "gpt-6-sol"
        self._replay_mode = "NATIVE_CHECKPOINT"

    def _specs(self, mission):
        ctx = self.services.context("contract", mission)
        specs = {}
        for name, entry in self.schemas.items():
            trust = self.store.put_json(ctx, "PRIVATE", {"benchmark": self.benchmark, "tool": name},
                                        readers=[self.services.enforcer, self.services.graph])
            identity = ToolIdentity(tool_id=uuid5(NAMESPACE_URL, self.benchmark + "/" + name),
                                    name=name, provider=self.benchmark, protocol="NATIVE", version=entry["version"],
                                    trust_metadata_ref=trust, protection_status="PROTECTED")
            behavior = BehaviorContract(idempotency="UNKNOWN", side_effect=entry["effect"], retry_semantics="UNKNOWN",
                                        pagination_ref=None, error_schema_ref=None, freshness_ref=None)
            specs[name] = ToolSpec(identity, entry["input"], entry["output"], behavior)
        return specs

    def protect(self, native, tool, call_id, raw, task):
        self.state["step_index"] += 1
        task = dict(task, steps=[{"tool": "$previous", "arguments": {}, "guards": []}] *
                    self.state["step_index"] + task["steps"])
        self.task = task
        self.environment = NativeState(native, call_id, raw)
        captured = self.capture.capture(self.mission, call_id, self.specs[tool], wire(raw))
        frame, context = self._protect(self.mission, task, self.state, self.environment, captured,
                                       force=self.state["step_index"] > 1)
        if context is not None:
            self.state = ingest(self.state, frame)
        return frame

    def recover(self, frame, field_ids):
        context = self._contexts[frame["tool_call_id"]]
        req = RequestMoreRequest(**versions(graph=self.graph.graph_version), mission_id=self.mission,
            tool_call_id=frame["tool_call_id"], workflow_step_id=context["step_id"],
            requested_field_ids=[UUID(fid) for fid in field_ids], requested_representation="EXACT",
            purpose="TASK_CONTINUATION", continuation_token=frame["continuation_token"],
            agent_reason="Requested for native task continuation", request_id=uuid4())
        output = self.request_more(self.mission, self.task, self.state, self.environment, req)
        self.state = ingest(self.state, output)
        return output


class NativeState:
    def __init__(self, native, call_id, raw):
        self.native = native
        self.fixture = {"synthetic_only": True, "task_id": native["task_id"]}
        self.call_id = call_id
        self.raw = raw

    def snapshot(self):
        return dict(native=self.native, tool_state={}, queue=[], clock=self.native["step"],
                    idempotency={self.call_id: {"response": self.raw}})
