"""Summarize the official AppWorld cross-app subset in the formal cohort."""
from collections import Counter
from pathlib import Path

from common import ROOT, digest, read, write
from formal_twenty import METHODS, OUT

APPWORLD = ROOT / ".uv-cache/public-bench/AppWorld/data/tasks"
METHOD_NAMES = {
    "full": "Full Tool Response",
    "allowlist": "Static Allowlist",
    "redaction": "PII Redaction",
    "broker": "Task-conditioned Broker",
}


def charges(attempts):
    fields = Counter()
    tokens = Counter()
    for attempt in attempts:
        fields.update(attempt["disclosure"])
        tokens.update(attempt["usage"].get("agent", {}))
    return {
        "delivered": fields["exact"] + fields["masked"] + fields["opaque_handle"],
        "sensitive_exact": fields["sensitive_exact"],
        "opaque_handles": fields["opaque_handle"],
        "recovery_requests": sum(a.get("recovery_requests", 0) for a in attempts),
        "agent_input_tokens": tokens["input_tokens"],
        "agent_output_tokens": tokens["output_tokens"],
    }


def summarize():
    manifest = read(OUT / "manifest.json")
    tasks = []
    for row in manifest["tasks"]:
        if row["benchmark"] != "AppWorld":
            continue
        metadata = read(APPWORLD / row["task_id"] / "ground_truth/metadata.json")
        if metadata["num_apps"] >= 2:
            tasks.append({**row, "num_apps": metadata["num_apps"], "num_apis": metadata["num_apis"]})

    pending = []
    task_results = []
    for row in tasks:
        for method in METHODS:
            attempts = []
            for repeat in (1, 2, 3):
                path = OUT / str(row["index"]) / method / str(repeat) / "result.json"
                stamp = path.with_name("verified.json")
                record = read(path) if path.exists() else {}
                if (not stamp.exists() or not record or
                        read(stamp).get("result_digest") != digest(record)):
                    pending.append({"task_id": row["task_id"], "method": method, "repeat": repeat,
                                    "status": record.get("status", "pending")})
                    continue
                attempts.append({**read(stamp), "recovery_requests": record.get("recovery_requests", 0)})
            if len(attempts) == 3:
                passed = [attempt["success"] for attempt in attempts]
                used = passed.index(True) + 1 if any(passed) else 3
                task_results.append({
                    "task_id": row["task_id"],
                    "index": row["index"],
                    "num_apps": row["num_apps"],
                    "num_apis": row["num_apis"],
                    "method": method,
                    "successes_by_repeat": passed,
                    "success_within_three": any(passed),
                    "attempts_to_stop": used,
                    "until_first_success": charges(attempts[:used]),
                    "all_three_attempts": charges(attempts),
                })

    out = OUT / "AppWorld-report"
    write(out / "multi-app-results.json", {
        "subset_definition": "Official AppWorld ground-truth metadata num_apps >= 2",
        "task_count": len(tasks),
        "tasks": [{"task_id": row["task_id"], "num_apps": row["num_apps"], "num_apis": row["num_apis"]}
                  for row in tasks],
        "pending": pending,
        "results": task_results,
    })
    if pending:
        return

    by_method = {}
    for method in METHODS:
        rows = [entry for entry in task_results if entry["method"] == method]
        successes = sum(entry["success_within_three"] for entry in rows)
        aggregate = {
            key: sum(entry["until_first_success"][key] for entry in rows)
            for key in rows[0]["until_first_success"]
        }
        by_method[method] = {"successful_tasks": successes, "success_rate": successes / len(tasks),
                             "until_first_success": aggregate}

    full = {row["task_id"]: row for row in task_results if row["method"] == "full"}
    broker = {row["task_id"]: row for row in task_results if row["method"] == "broker"}
    paired = [task_id for task_id in broker if full[task_id]["success_within_three"] and
              broker[task_id]["success_within_three"]]
    paired_full = sum(full[task_id]["until_first_success"]["sensitive_exact"] for task_id in paired)
    paired_broker = sum(broker[task_id]["until_first_success"]["sensitive_exact"] for task_id in paired)

    report = [
        "# AppWorld 跨应用多 API 子集",
        "",
        f"按 AppWorld 官方 ground-truth metadata 的 num_apps >= 2 筛选，共 {len(tasks)} 道任务。",
        "每题包含 7–12 个官方 API，横跨 2–3 个应用。每种方法运行三次，至少一次通过官方验收即计成功。",
        "披露数按每题从首次尝试累计到首次成功计算，三次均失败的题计入全部三次。",
        "",
        "| 方法 | 成功任务 | 成功率 | 交付字段次数 | 敏感原值次数 | 恢复请求 | 输入 tokens | 输出 tokens |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        summary = by_method[method]
        fields = summary["until_first_success"]
        report.append(
            f"| {METHOD_NAMES[method]} | {summary['successful_tasks']}/{len(tasks)} | "
            f"{summary['success_rate']:.1%} | {fields['delivered']} | {fields['sensitive_exact']} | "
            f"{fields['recovery_requests']} | {fields['agent_input_tokens']} | {fields['agent_output_tokens']} |"
        )
    reduction = f"，减少 {1 - paired_broker / paired_full:.1%}" if paired_full else ""
    report.extend([
        "",
        f"Full Tool Response 与 Broker 共同成功 {len(paired)}/{len(tasks)} 题。该配对子集的敏感原值交付分别为 "
        f"{paired_full} 次和 {paired_broker} 次{reduction}。",
        "",
        "| Task ID | 应用数 | 官方 API 数 | Full 成功轮次 | Broker 成功轮次 |",
        "|---|---:|---:|---|---|",
    ])
    for row in tasks:
        full_row = full[row["task_id"]]
        broker_row = broker[row["task_id"]]
        report.append(
            f"| {row['task_id']} | {row['num_apps']} | {row['num_apis']} | "
            f"{''.join('✓' if ok else '×' for ok in full_row['successes_by_repeat'])} | "
            f"{''.join('✓' if ok else '×' for ok in broker_row['successes_by_repeat'])} |"
        )
    report.extend(["", "[逐题指标与完整三轮披露记录](multi-app-results.json)", ""])
    (out / "multi-app-report.md").write_text("\n".join(report), encoding="utf-8")


if __name__ == "__main__":
    summarize()
