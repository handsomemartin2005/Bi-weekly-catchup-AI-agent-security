"""Queue the AgentDojo training-size and execution-model comparisons."""

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep


HERE = Path(__file__).resolve().parent


def execute(script, arguments, *, model, sandbox="", training="", exact=False, disabled=False):
    env = dict(os.environ, AGENTDOJO_RERUN_MODEL=model, AGENTDOJO_CONTROL_MODEL=model,
               AGENTDOJO_M9_MODEL=sandbox, AGENTDOJO_DIRECT_FIELDS="0" if sandbox else "1",
               AGENTDOJO_GRAPH_DISABLED="1" if disabled else "0", AGENTDOJO_GRAPH_TRAINING_TASKS=training,
               AGENTDOJO_GRAPH_EXACT_ONLY="1" if exact else "0")
    # An absent training count means the standard graph protocol.
    if not training:
        del env["AGENTDOJO_GRAPH_TRAINING_TASKS"]
    print(script, *arguments, model, sandbox, training, flush=True)
    return subprocess.run([sys.executable, str(HERE / script), *arguments], env=env).returncode


def graph_run(model, *, sandbox="", training="", exact=False, disabled=False, workers=1, attempts=2):
    script = "agentdojo_graph_rerun.py"
    settings = dict(model=model, sandbox=sandbox, training=training, exact=exact, disabled=disabled)
    if execute(script, ["prepare"], **settings):
        return False
    for attempt in range(attempts):
        if execute(script, ["batch", "--workers", str(workers)], **settings) == 0:
            return True
        if attempt + 1 < attempts:
            sleep(20)
    return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("study", choices=("training", "resume-empty-graph", "models"))
    parser.add_argument("--serial", action="store_true")
    args = parser.parse_args()
    results = {}
    if args.study == "training":
        with ThreadPoolExecutor(max_workers=1 if args.serial else 3) as pool:
            retry = dict(attempts=4, workers=2)
            jobs = {"off": pool.submit(graph_run, "gpt-6-sol", disabled=True, **retry),
                    "exact": pool.submit(graph_run, "gpt-6-sol", exact=True, **retry)}
            for n in (5, 8):
                jobs[str(n)] = pool.submit(graph_run, "gpt-6-sol", training=str(n), **retry)
            results.update((name, job.result()) for name, job in jobs.items())
    elif args.study == "resume-empty-graph":
        results["no_graph"] = graph_run("gpt-6-sol", disabled=True, attempts=4)
    else:
        results["glm-full"] = execute("agentdojo_matched_controls.py", ["batch", "--workers", "1"],
                                      model="glm-5.3") == 0
        for model in ("deepseek-v4-pro", "glm-5.3"):
            results[model] = graph_run(model)
    print(results, flush=True)
    sys.exit(0 if all(results.values()) else 1)
