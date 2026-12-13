"""Shared baseline records for the public benchmark adapters."""
import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

MODEL = "deepseek-v4-pro"
BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "benchmarks/results/public-baselines"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def client():
    from openai import OpenAI
    return OpenAI(base_url=BASE_URL, api_key=os.environ["DEEPSEEK_API"].strip(), timeout=90, max_retries=2)


@contextmanager
def formal_request_slot(folder, max_concurrent=4):
    if os.name!="nt" or "formal-60" not in folder.parts:
        yield
        return
    import msvcrt
    directory=ROOT/"benchmarks/results/private/formal-60/slots"
    directory.mkdir(parents=True,exist_ok=True)
    while True:
        for i in range(max_concurrent):
            with (directory/str(i)).open("a+b") as lock:
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                except OSError:
                    continue
                try:
                    yield
                finally:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
                return
        time.sleep(0.4)


def completion(api, folder, role, messages, tools=None, *, tool_choice=None):
    params = dict(model=MODEL, messages=messages, temperature=0, max_tokens=2048)
    if MODEL.startswith("deepseek"):
        params["extra_body"] = {"thinking": {"type": "disabled"}}
    if tools:
        params["tools"] = tools
    if tool_choice is not None:
        params["tool_choice"] = tool_choice
    with formal_request_slot(folder):
        reply = api.chat.completions.create(**params)
    with (folder / "model_calls.jsonl").open("a", encoding="utf-8") as stream:
        print(json.dumps({"role": role, "request": params, "response": reply.model_dump()},
                         ensure_ascii=False), file=stream)
    if reply.model != MODEL:
        raise ValueError(f"Expected {MODEL}, provider returned {reply.model}")
    return reply

