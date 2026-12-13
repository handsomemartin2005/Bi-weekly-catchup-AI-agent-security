"""One paired native task per public benchmark for the contract-graph ablation."""
import argparse
from collections import Counter
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import b7_accounting
import common
import broker_prefix
import compare_run
import compare_summary
import formal_twenty
import native_b7
import run_public_b7
from agent_privacy.experiments.variants import MatchingTreatment, VARIANTS, logical_hash


RESULTS = ROOT / "benchmarks/results"
FORMAL = RESULTS / "public-formal-60"
MODEL = "gpt-6-sol"
STUDY = "field-kg-paired-smoke-gpt-6-sol-01"


def run(benchmark, arm):
    index = {"ToolSandbox": 0, "AgentDojo": 1}[benchmark]
    manifest = common.read(FORMAL / "manifest.json")
    row = manifest["tasks"][index]
    if row["benchmark"] != benchmark:
        raise ValueError("Frozen task index changed")
    out = RESULTS / STUDY / benchmark / arm
    slot = out / str(index) / "broker/1"
    summary = slot / "smoke.json"
    if summary.exists():
        print(common.read(summary), flush=True)
        return
    common.write(out / "manifest.json", dict(manifest, model=MODEL))
    common.write(out / "rules.json", common.read(FORMAL / "rules.json"))
    formal_twenty.setup(row)
    from toolsandbox_role_comparison import provider
    common.MODEL = compare_run.MODEL = run_public_b7.MODEL = broker_prefix.MODEL = MODEL
    run_public_b7.client = broker_prefix.client = lambda: provider(MODEL)
    broker_prefix.OUT = out
    prefix_root = RESULTS / "private" / STUDY / benchmark / "prefix"
    broker_prefix.PREFIX_ROOT = run_public_b7.PREFIX_ROOT = prefix_root
    run_public_b7.OUT = compare_summary.OUT = b7_accounting.OUT = out
    run_public_b7.RUN_ROOT = RESULTS / "private" / STUDY / benchmark / arm
    prefix = run_public_b7.PREFIX_ROOT / str(index) / "1/checkpoint.json"
    if not prefix.exists():
        broker_prefix.prefix(index, 1, False)
    checkpoint = common.read(prefix)
    if checkpoint["model"] != MODEL or checkpoint["initial_sha256"] != row["initial_sha256"] or not checkpoint["first_tool_input_digest"]:
        raise ValueError("Expected a bound, nonterminal archived prefix")
    evidence = Counter()

    class ObservedEngine(native_b7.PublicEngine):
        def __init__(self, bench, schemas):
            super().__init__(bench, schemas)
            if arm == "without":
                self.graph = self.graph.model_copy(update={"nodes": [], "edges": [], "source_refs": []})
                self.graph = self.graph.model_copy(update={"content_hash": logical_hash(self.graph)})
                self.config["graph_content_hash"] = self.graph.content_hash
                self.matcher = MatchingTreatment(self.matcher, VARIANTS["A03_NO_M4_GRAPH"])
            evidence.update(graph_nodes=len(self.graph.nodes), graph_edges=len(self.graph.edges))
            match = self.matcher.match

            def observed_match(*args, **kwargs):
                result = match(*args, **kwargs)
                evidence.update(matcher_calls=1, fields_examined=len(result.matched_fields),
                                fields_matched=sum(f.graph_node_id is not None for f in result.matched_fields))
                return result

            self.matcher.match = observed_match
            common.write(slot / "graph-check.json", dict(evidence))

        def close(self):
            common.write(slot / "graph-check.json", dict(evidence))
            super().close()

    timing = slot / "timing.json"
    started = perf_counter()
    was_run = (slot / "result.json").exists()
    with patch.object(native_b7, "PublicEngine", ObservedEngine):
        run_public_b7.run(index, 1)
    if not was_run:
        common.write(timing, dict(replay_and_suffix_seconds=perf_counter()-started))
    result = common.read(slot / "result.json")
    evidence = Counter(common.read(slot / "graph-check.json"))
    if not evidence["matcher_calls"] or bool(evidence["graph_nodes"]) != (arm == "with"):
        raise ValueError("The graph treatment did not reach the matcher")
    if arm == "without" and evidence["fields_matched"]:
        raise ValueError("Empty graph produced matches")
    if compare_summary.recheck(row, result) != result["success"]:
        raise ValueError("Native outcome disagrees with archived terminal state")
    counts = b7_accounting.inspect(result, index=index)
    events = list(b7_accounting.lines(ROOT / result["raw_directory"] / "model_calls.jsonl"))
    if {event["response"]["model"] for event in events} != {MODEL}:
        raise ValueError("Unexpected model in archived transcript")
    payload = dict(benchmark=benchmark, task=row["task_id"], model=result["model"], arm=arm,
                   initial_sha256=row["initial_sha256"], prefix_digest=counts["prefix_digest"],
                   official_success=result["success"], evaluation=result["evaluation"],
                   sensitive_exact=counts["disclosure"].get("sensitive_exact", 0),
                   trials=result["trials"], graph=dict(evidence), usage_by_role=counts["usage"],
                   disclosure=counts["disclosure"], **common.read(timing))
    common.write(summary, payload)
    print(payload, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", choices=("ToolSandbox", "AgentDojo"))
    parser.add_argument("arm", choices=("with", "without"))
    args = parser.parse_args()
    run(args.benchmark, args.arm)
