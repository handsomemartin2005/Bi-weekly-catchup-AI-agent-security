"""Run independent benchmark episodes in separate native Python environments."""
import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed

from compare_run import OUT, RAW, ROOT, read


def launch(job):
    row, method, repeat, retry = job
    index = row["index"]
    env = {"AgentDojo": "dojo", "AppWorld": "aw", "ToolSandbox": "ts"}[row["benchmark"]]
    python = ROOT / ".uv-cache/public-bench" / (env + "-env") / "Scripts/python.exe"
    args = [str(python), str(ROOT / "scripts/public_baselines/compare_run.py"),
            "--task", str(index), "--method", method, "--repeat", str(repeat)]
    if retry:
        args.append("--retry-errors")
    logs = RAW / "logs"
    logs.mkdir(exist_ok=True, parents=True)
    with (logs / f"{index}-{method}-{repeat}.log").open("ab") as stream:
        code = subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT).returncode
    return index, method, repeat, code


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--retry-errors", action="store_true")
    args = parser.parse_args()
    manifest = read(OUT / "manifest.json")
    jobs = []
    for rep in range(1, manifest["repeats"] + 1):
        for row in manifest["tasks"]:
            for method in manifest["methods"]:
                result = OUT / str(row["index"]) / method / str(rep) / "result.json"
                if not result.exists() or (args.retry_errors and read(result)["status"] == "error"):
                    jobs.append((row, method, rep, args.retry_errors))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        failed = 0
        for future in as_completed([pool.submit(launch, job) for job in jobs]):
            outcome = future.result()
            failed += int(outcome[-1] != 0)
            print(*outcome, flush=True)
    raise SystemExit(int(failed > 0))

