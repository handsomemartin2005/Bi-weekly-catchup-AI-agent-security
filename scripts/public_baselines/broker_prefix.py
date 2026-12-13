"""Capture and replay a native episode up to its first protected model input."""
import argparse
import json
from tempfile import TemporaryDirectory
from pathlib import Path

from common import MODEL, ROOT, client, completion, digest, read, write
from compare_run import OUT, run_aw, run_dojo, run_ts

PREFIX_ROOT=ROOT/"benchmarks/results/private/broker-prefix-01"


class AtToolResponse(Exception):
    pass


def prefix(index, repeat, verify, at_boundary=None, model_for_role=None):
    from openai.types.chat import ChatCompletion

    manifest = read(OUT / "manifest.json")
    row = manifest["tasks"][index]
    root = PREFIX_ROOT / str(index) / str(repeat)
    root.mkdir(parents=True, exist_ok=True)
    metadata = root / "checkpoint.json"
    if verify:
        record = read(metadata)
        if record["initial_sha256"] != row["initial_sha256"] or record["model"] != MODEL:
            raise ValueError("Checkpoint binding changed")
    elif metadata.exists():
        raise FileExistsError(metadata)
    log = root / "model_calls.jsonl"
    previous = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    position = 0
    endpoint = None

    def hook(api, folder, role, messages, tools):
        nonlocal position, endpoint
        if str(role).lower() == "agent" and any(m["role"] == "tool" for m in messages):
            endpoint = digest([str(role), messages, tools])
            if at_boundary is not None:
                if not verify or record["first_tool_input_digest"] != endpoint:
                    raise ValueError("Unverified tool boundary")
                at_boundary(row, messages, tools)
            raise AtToolResponse()
        if position < len(previous):
            event = previous[position]
            req = event["request"]
            expected_model = model_for_role(role) if model_for_role else MODEL
            if (event["role"], req["model"], req["messages"], req.get("tools")) != (role, expected_model, messages, tools or None):
                raise ValueError("Model input changed during native prefix replay")
            reply = ChatCompletion(**event["response"])
        elif verify:
            raise ValueError("Replay exhausted saved model responses")
        else:
            reply = completion(api, root, role, messages, tools)
        position += 1
        return reply

    adapters = {"ToolSandbox": run_ts, "AppWorld": run_aw, "AgentDojo": run_dojo}
    # The native SDK constructors take a client even during offline replay.
    from openai import OpenAI
    api = OpenAI(api_key="unused-offline") if verify else client()
    with TemporaryDirectory(dir=root) as tmp:
        try:
            outcome = adapters[row["benchmark"]](row, Path(tmp), api, hook)
        except AtToolResponse:
            outcome = None
    result = dict(task_id=row["task_id"], benchmark=row["benchmark"], repeat=repeat,
                  initial_sha256=row["initial_sha256"], model=MODEL, model_calls=position,
                  first_tool_input_digest=endpoint, terminal_without_tool_input=outcome is not None)
    if outcome is not None:
        result["official_success_before_first_delivery"] = bool(outcome[0])
    if position < len(previous):
        raise ValueError("Unused responses during prefix replay")
    if verify:
        if result != record:
            raise ValueError("Native prefix did not reproduce the saved boundary")
    else:
        write(metadata, result)
    print(row["benchmark"], index, repeat, "verified" if verify else "saved", position)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=int, choices=range(8))
    parser.add_argument("repeat", type=int, choices=range(1, 4))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    prefix(args.index, args.repeat, args.verify)
