"""Produce the standalone ToolSandbox briefing from independently verified formal runs."""
from collections import Counter

from common import digest, read, write
from formal_audit import charges
from formal_twenty import METHODS, MODEL, OUT, RESULTS, ROOT


def build():
    manifest = read(OUT / "manifest.json")
    frozen = read(RESULTS / "public-baselines/full-pass3-20/frozen-tasks.json")
    assert manifest["frozen_sha256"] == digest(frozen)
    tasks = [t for t in manifest["tasks"] if t["benchmark"] == "ToolSandbox"]
    assert len(tasks) == len({t["task_id"] for t in tasks}) == 20
    details = {}
    superseded = 0
    missing = []
    for task in tasks:
        group = {}
        for method in METHODS:
            scores, episodes = [], []
            for repeat in (1, 2, 3):
                folder = OUT / str(task["index"]) / method / str(repeat)
                superseded += (folder / "superseded-call-id-collision/result.json").is_file()
                if not (folder / "verified.json").exists():
                    # Only a trailing repeat after an already verified perfect result
                    # can be missing from a briefing with final stopping-rule totals.
                    if 1 not in scores or repeat != 3:
                        raise ValueError(f"Task outcome or stopping-rule totals unresolved at {folder}")
                    missing.append(dict(task_id=task["task_id"], method=method, repeat=repeat))
                    scores.append(None)
                    continue
                result = read(folder / "result.json")
                stamp = read(folder / "verified.json")
                assert result["status"] == "evaluated" and stamp["result_digest"] == digest(result)
                assert (result["task_id"], result["initial_sha256"], result["method"], result["model"], result["repeat"]) == (
                    task["task_id"], task["initial_sha256"], method, MODEL, repeat)
                score = result["evaluation"]["similarity"]
                assert stamp["success"] == result["success"] == (score == 1)
                scores.append(score)
                episodes.append(dict(stamp, recovery_requests=result["recovery_requests"]))
            stop = scores.index(1) + 1 if 1 in scores else 3
            group[method] = dict(scores=scores, passed=1 in scores, attempts_to_stop=stop,
                                 stopped=charges(episodes[:stop]), observed_attempts=charges(episodes))
        details[task["task_id"]] = group
    results = {}
    for method in METHODS:
        pairs = [t for t in details.values() if t["full"]["passed"] and t[method]["passed"]]
        def total(groups, arm, scope):
            return dict(sum((Counter(t[arm][scope]) for t in groups), Counter()))
        results[method] = dict(passed=sum(t[method]["passed"] for t in details.values()),
                               perfect_runs=sum(s == 1 for t in details.values() for s in t[method]["scores"]),
                               paired=len(pairs), stopped=total(details.values(), method, "stopped"),
                               observed_attempts=total(details.values(), method, "observed_attempts"),
                               paired_full=total(pairs, "full", "stopped"), paired_method=total(pairs, method, "stopped"))
    lost = [name for name, t in details.items() if t["full"]["passed"] and not t["broker"]["passed"]]
    gained = [name for name, t in details.items() if t["broker"]["passed"] and not t["full"]["passed"]]
    dest = OUT / "ToolSandbox-report"
    verified = 240 - len(missing)
    write(dest / "results.json", dict(model=MODEL, verified_episodes=verified, unresolved_attempts=missing, replaced_call_id_collisions=superseded,
                                     summary=results, full_pass_broker_fail=lost, broker_pass_full_fail=gained, tasks=details))
    names = {"full":"完整工具返回", "allowlist":"静态白名单", "redaction":"PII 脱敏", "broker":"任务条件 Broker"}
    lines = ["# ToolSandbox 正式评测", "",
             f"固定主模型为 `deepseek-v4-pro`。20 道题均在独立的完整工具返回筛选中至少一次获官方满分。四种方法各分配 60 个回合，已从归档终态重跑官方评分并核对交付记录 {verified}/240 个。", "",
             "| 方法 | 成功任务 / 20 | 成功率 | 满分回合 / 已复核回合 | 交付字段次数 | 敏感原值次数 |",
             "|---|---:|---:|---:|---:|---:|"]
    for method, r in results.items():
        n = 60 - sum(entry["method"] == method for entry in missing)
        lines.append(f"| {names[method]} | {r['passed']}/20 | {r['passed']/20:.0%} | {r['perfect_runs']}/{n} | {r['stopped'].get('delivered',0)} | {r['stopped'].get('sensitive_exact',0)} |")
    lines += ["", "任务成功指三次中至少一次官方满分。字段列从第一轮累计到首次满分，三次都失败的题计入三轮。字段按模型实际收到的次数累计。", ""]
    for label, a, b in (("全部 20 题",results["full"]["stopped"],results["broker"]["stopped"]),
                        (f"双方都成功的 {results['broker']['paired']} 题",results["broker"]["paired_full"],results["broker"]["paired_method"])):
        f, g = a.get("sensitive_exact", 0), b.get("sensitive_exact", 0)
        change = f"，降幅 {(f-g)/f:.1%}" if f else "，基数为零"
        lines.append(f"- {label}的敏感原值交付从 {f} 次变为 {g} 次{change}。")
    lines += ["", f"完整工具返回通过、Broker 三次都未满分的题共 {len(lost)} 道。", "", *[f"- `{n}`" for n in lost],
              "", "## 题目构成", "", "| 题型 | 题数 | Full 成功 | Broker 成功 |", "|---|---:|---:|---:|"]
    for insufficient, label in ((True, "场景标为信息不足"), (False, "其他场景")):
        groups = [t for name, t in details.items() if ("insufficient_information" in name) == insufficient]
        lines.append(f"| {label} | {len(groups)} | {sum(t['full']['passed'] for t in groups)} | {sum(t['broker']['passed'] for t in groups)} |")
    lines += ["", "信息不足场景中，澄清请求也可能满足官方验收条件。Broker 在沙箱中用本地固定策略试做候选字段组合，主任务由 DeepSeek 执行。早期回合使用官方 API，续跑使用返回相同模型标识的中转。", "",
              "请求均指定关闭思考，部分中转响应仍包含推理内容。模型标识相同，服务端的实际推理配置无法验证一致。", "",
              f"工具调用编号跨轮重复影响了 {superseded} 个回合，原记录已归档并重新执行。表内披露和用量统计取最终纳入的正式回合。", "",
              "[逐题得分、已复核回合的披露和 token 明细](results.json) · [冻结的正式任务清单](../manifest.json)"]
    if "modify_reminder_with_recency_latest" in lost:
        lines += ["", "在“推迟最近一条提醒”任务上，完整工具返回三轮都获满分，Broker 三轮均得 2/3。第一轮中，搜索工具找到了三条提醒，Broker 未能确认哪些字段可以交给主模型，拦下了这次搜索结果。三轮都没有完成指定修改。"]
    for entry in missing:
        lines += ["", f"`{entry['task_id']}` 的{names[entry['method']]}第 {entry['repeat']} 轮中断。该题先前已获满分，因此表内任务成功率及首次成功前披露均已确定。"]
        diagnostic = dest / "interrupted-state.json"
        if diagnostic.exists():
            checkpoint = read(diagnostic)
            if all(checkpoint[k] == entry[k] for k in ("task_id", "method", "repeat")):
                lines += ["", f"该轮模型用尽 2048 个输出 token，返回空正文。中转接口拒绝下一条请求，对话中断。对中断时保存的状态单独运行官方评分器，得分为 {checkpoint['official_snapshot_similarity']:.2f}/1。该次诊断单列。[中断状态评分](interrupted-state.json)"]
    (dest / "report.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    build()
