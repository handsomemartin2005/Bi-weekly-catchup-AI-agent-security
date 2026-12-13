"""Aggregate the frozen allocations after archived state and disclosure verification."""
from collections import Counter
from pathlib import Path

from b7_accounting import lines, inspect
from common import ROOT, read, write
from compare_run import OUT
from compare_summary import reduction, tally


def main():
    manifest = read(OUT/"manifest.json")
    tasks = []
    controls = {}
    brokers = {}
    for row in manifest["tasks"]:
        i = row["index"]
        for rep in (1,2,3):
            key = (i,rep)
            path = OUT/str(i)/"broker"/str(rep)/"result.json"
            r = read(path)
            controls[key] = read(OUT/str(i)/"full"/str(rep)/"result.json")
            if not r.get("official_rechecked"):
                raise ValueError("Missing state and provider replay for " + str(path))
            brokers[key] = r
        b = [brokers[i,rep] for rep in (1,2,3)]
        f = [controls[i,rep] for rep in (1,2,3)]
        tasks.append(dict(index=i, benchmark=row["benchmark"], task_id=row["task_id"],
            full=sum(x["success"] for x in f), broker=sum(x["success"] for x in b),
            lost_repeats=[x["repeat"] for x,y in zip(b,f) if y["success"] and not x["success"]],
            denials=[x["denial"] for x in b],disclosure=tally(b),full_disclosure=tally(f)))
    stable = [t["index"] for t in tasks if t["broker"]==3]
    paired = [t["index"] for t in tasks if t["broker"]==t["full"]==3]
    bpair = [r for (i,_),r in brokers.items() if i in paired]
    fpair = [r for (i,_),r in controls.items() if i in paired]
    chosen = {r["raw_directory"] for r in brokers.values()}
    all_calls = {}
    extras = []
    private = ROOT/"benchmarks/results/private/native-b7-01"
    for folder in sorted(private.glob("*/*/*")):
        if not folder.is_dir():
            continue
        idx,rep = map(int,folder.parts[-3:-1])
        rel = folder.relative_to(ROOT).as_posix()
        calls = list(lines(folder/"model_calls.jsonl"))
        for c in calls:
            uid = c["response"]["id"]
            data = (c["role"].lower(),c["response"]["usage"])
            if uid in all_calls and all_calls[uid]!=data:
                raise ValueError("Conflicting usage for a provider response")
            all_calls[uid]=data
        if rel in chosen:
            continue
        r = dict(benchmark=manifest["tasks"][idx]["benchmark"],repeat=rep,raw_directory=rel)
        # In interrupted attempts a protected frame can be prepared without
        # reaching the provider. Those attempts still retain their transcripts.
        try:
            audit = inspect(r,index=idx)
            counts=audit["disclosure"]
        except ValueError as exc:
            counts=None
            r["verification_error"]=str(exc)
        extras.append(dict(**r,recorded_calls=len(calls),disclosure=counts))
    paid=Counter()
    for role,u in all_calls.values():
        paid[role+"_calls"]+=1
        paid[role+"_input_tokens"]+=u["prompt_tokens"]
        paid[role+"_output_tokens"]+=u["completion_tokens"]
    runs = list(brokers.values())
    summary=dict(model=manifest["model"], tasks=tasks, qualified_tasks=len(tasks), stable_tasks=len(stable),
        successful_runs=sum(x["success"] for x in runs), matched_full_success_broker_failure=sum(len(t["lost_repeats"]) for t in tasks),
        total_runs=len(runs),full=tally(controls.values()),broker=tally(runs),paired_tasks=paired,
        paired_full=tally(fpair),paired_broker=tally(bpair),paired_reduction=reduction(bpair,fpair),
        catalog_entries=sum(r["disclosure"].get("catalog_entries",0) for r in runs),
        failed_disclosure=tally(r for r in runs if not r["success"]),
        recovery_requests=sum(r["recovery_requests"] for r in runs),
        usage={role:dict(sum((Counter(r["usage"].get(role,{})) for r in runs),Counter())) for role in ("agent","user")},
        trials=dict(sum((Counter(r["trials"]) for r in runs),Counter())),
        superseded_and_interrupted=extras,provider_usage_including_pilots_deduplicated=paid)
    write(OUT/"broker-summary.json",summary)
    report=["# 三个公开环境的 Broker 实验","",
        f"固定主模型为 `{manifest['model']}`。从 20 道候选题中独立筛出 8 道基线 3/3 的任务。每种方法从冻结初态执行三次，共 96 个正式试次。所有正式试次均从归档终态复核官方验收。","",
        "| 环境与任务 | Full 成功 | Broker 成功 | Full 成功且 Broker 失败的轮次 |",
        "|---|---:|---:|---|"]
    for t in tasks:
        report.append(f"| {t['benchmark']} · `{t['task_id']}` | {t['full']}/3 | {t['broker']}/3 | {', '.join(map(str,t['lost_repeats'])) or '无'} |")
    report.extend(["","## 任务保持与披露","",
        "| 方法 | 成功试次 / 24 | 稳定完成任务 / 8 | 全集交付字段 | 全集敏感原值 | 主模型输入 tokens | 主模型输出 tokens |",
        "|---|---:|---:|---:|---:|---:|---:|"])
    for row in read(OUT/"summary.json"):
        if row["scope"]=="all":
            d=row["disclosure_all"]
            report.append(f"| {row['method']} | {row['successful_runs']} | {row['stable_tasks']} | {d['delivered']:,} | {d['sensitive_exact']:,} | {row['agent_input_tokens']:,} | {row['agent_output_tokens']:,} |")
    d=summary["broker"]
    usage=summary["usage"]["agent"]
    report.append(f"| Task-conditioned Broker | {summary['successful_runs']} | {len(stable)} | {d['delivered']:,} | {d['sensitive_exact']:,} | {usage['input_tokens']:,} | {usage['output_tokens']:,} |")
    report.extend(["",f"在 Full 和 Broker 都通过 3/3 的 {len(paired)} 道题上，交付字段由 {tally(fpair)['delivered']} 降至 {tally(bpair)['delivered']}，敏感原值由 {tally(fpair)['sensitive_exact']} 降至 {tally(bpair)['sensitive_exact']}。每次工具返回首次送达主模型时按原始标量字段计数。字段目录另有 {summary['catalog_entries']} 个条目。失败轮次累计交付 {summary['failed_disclosure']['delivered']} 个字段，其中 {summary['failed_disclosure']['sensitive_exact']} 个是敏感原值。","",
        "## 实验口径","",
        "主模型使用保存并核验的首个工具调用前缀。M9 按任务指令和公开工具运行本地固定分支策略，在原生状态副本上执行，每个进入评估的字段组合探索 20 次，入选组合另外确认 20 次。分支验收使用官方业务状态。分支成功率描述这套固定策略。正式 DeepSeek 试次独立记录最终任务成功。","",
        "AgentDojo 仅运行正常用户任务。ToolSandbox 使用官方里程碑满分，AgentDojo 使用 utility，AppWorld 恢复业务数据库执行逐项断言。Broker 在拒绝返回后继续向主模型交付错误状态，模型仍可以请求原生工具。累计披露统计字段原值和表示。工具调用参数、动态工具定义、键名与目录元数据另有模型输入归档。","",
        "AgentDojo 和 ToolSandbox 有 10 个早期分配在本地分支适配代码冻结前启动，包括成功和失败。相应试次统一从原初态补跑，先前输出归档在各轮 pre-freeze.json。机器可读汇总保留正式分配之外的所有尝试，并按供应方响应 ID 对前缀及额外调用的 token 去重。这 8 道任务来自定向筛选。","",
        "[逐题汇总与额外尝试](broker-summary.json) · [冻结任务清单](manifest.json) · [归档复核结果](rechecked) · [三种对照的完整报告](report.md)",""])
    (OUT/"broker-report.md").write_text("\n".join(report),encoding="utf8")


if __name__=="__main__":
    main()
