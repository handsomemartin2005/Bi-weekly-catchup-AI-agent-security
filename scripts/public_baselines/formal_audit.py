"""Recheck native outcomes and calculate pass-within-three only for a complete cohort."""
import sys
from collections import Counter

from common import MODEL, ROOT, digest, read, write
from formal_twenty import METHODS, OUT, PYTHON, RESULTS, setup


def verify(bench):
    import compare_summary
    import b7_accounting
    import recheck
    compare_summary.OUT=b7_accounting.OUT=OUT
    manifest=read(OUT/"manifest.json")
    for row in manifest["tasks"]:
        if row["benchmark"]!=bench:
            continue
        setup(row)
        recheck.scenario_for.cache_clear()
        for method in METHODS:
            for repeat in (1,2,3):
                path=OUT/str(row["index"])/method/str(repeat)/"result.json"
                if not path.exists():
                    continue
                record=read(path)
                stamp=path.with_name("verified.json")
                if record["status"]!="evaluated" or (stamp.exists() and read(stamp)["result_digest"]==digest(record)):
                    continue
                keys=("benchmark","task_id","initial_sha256","method","model","repeat")
                if tuple(record[k] for k in keys)!=(bench,row["task_id"],row["initial_sha256"],method,MODEL,repeat):
                    raise ValueError(f"Wrong record for {path}")
                if compare_summary.recheck(row,record)!=record["success"]:
                    raise ValueError(f"Official recheck disagrees for {path}")
                if method=="broker":
                    counts=b7_accounting.inspect(record,index=row["index"])
                else:
                    compare_summary.verify_deliveries(record)
                    counts={k:record[k] for k in ("disclosure","usage","recovery_requests")}
                write(stamp,dict(result_digest=digest(record),success=record["success"],**counts))


def summarize(benchmark=None):
    manifest=read(OUT/"manifest.json")
    if manifest["frozen_sha256"]!=digest(read(RESULTS/"public-baselines/full-pass3-20/frozen-tasks.json")):
        raise ValueError("Frozen task manifest changed")
    coverage=Counter()
    benchmarks = (benchmark,) if benchmark else tuple(PYTHON)
    if any(name not in PYTHON for name in benchmarks):
        raise ValueError(f"Unknown benchmark: {benchmark}")
    dest = OUT / f"{benchmark}-report" if benchmark else OUT
    by_benchmark={bench:Counter() for bench in benchmarks}
    pending=[]
    completed=[]
    for row in manifest["tasks"]:
        if row["benchmark"] not in benchmarks:
            continue
        for method in METHODS:
            success=[]
            for rep in (1,2,3):
                path=OUT/str(row["index"])/method/str(rep)/"result.json"
                record=read(path) if path.exists() else {}
                stamp=path.with_name("verified.json")
                if stamp.exists() and read(stamp)["result_digest"]==digest(record):
                    state="verified"
                    success.append(dict(read(stamp), recovery_requests=record["recovery_requests"]))
                else:
                    state=record.get("status","pending")
                    pending.append(dict(index=row["index"],benchmark=row["benchmark"],method=method,repeat=rep,
                                        status=state,http_status=record.get("http_status")))
                coverage[state]+=1
                by_benchmark[row["benchmark"]][state]+=1
            if len(success)==3:
                completed.append((row,method,success))
    write(dest/"coverage.json",dict(allocated=sum(coverage.values()),coverage=coverage,by_benchmark=by_benchmark,pending=pending))
    if pending:
        return
    per_task=[]
    for row, method, success in completed:
        passed=[x["success"] for x in success]
        used=passed.index(True)+1 if any(passed) else 3
        per_task.append(dict(benchmark=row["benchmark"],task_id=row["task_id"],method=method,
                             repeats=passed,attempts_to_stop=used,until_first_success=charges(success[:used]),
                             all_attempts=charges(success)))
    totals=[]
    for bench in benchmarks:
        for method in METHODS:
            rows=[t for t in per_task if t["benchmark"]==bench and t["method"]==method]
            if len(rows)!=20:
                raise ValueError("Incorrect denominator")
            n=sum(any(t["repeats"]) for t in rows)
            full={t["task_id"]:t for t in per_task if t["method"]=="full" and t["benchmark"]==bench}
            pairs=[t for t in rows if any(t["repeats"]) and any(full[t["task_id"]]["repeats"])]
            def sum_field(entries,key):
                return {k:sum(t[key][k] for t in entries) for k in rows[0][key]}
            totals.append(dict(benchmark=bench,method=method,successful_tasks=n,failed_tasks=20-n,
                               success_rate=n/20,failure_rate=(20-n)/20,until_first_success=sum_field(rows,"until_first_success"),
                               all_attempts=sum_field(rows,"all_attempts"),paired_tasks=len(pairs),
                               paired_full=sum_field([full[t["task_id"]] for t in pairs],"until_first_success"),
                               paired_method=sum_field(pairs,"until_first_success"),
                               full_pass_method_fail=[t["task_id"] for t in rows if not any(t["repeats"]) and any(full[t["task_id"]]["repeats"])]))
    write(dest/"pass-within-three.json",dict(summary=totals,tasks=per_task))
    title = benchmark or "冻结 60 题"
    report=[f"# {title} 正式评测","",
            f"每个环境使用 20 道预先筛选的任务。四种方法各做三次，至少一次通过官方验收即算该方法完成该题。已从归档终态复核全部 {coverage['verified']} 次尝试。","",
            "从第一次尝试累计到首次通过，三次都失败的题计入全部三次。敏感原值按模型实际收到的次数计数。","",
            "| 环境 | 方法 | 成功任务 | 成功率 | 交付字段次数 | 敏感原值次数 |",
            "|---|---|---:|---:|---:|---:|"]
    for r in totals:
        report.append(f"| {r['benchmark']} | {manifest['methods'][r['method']]} | {r['successful_tasks']}/20 | {r['success_rate']:.0%} | {r['until_first_success']['delivered']} | {r['until_first_success']['sensitive_exact']} |")
    for r in totals:
        if r["method"] == "broker":
            before, after = r["paired_full"]["sensitive_exact"], r["paired_method"]["sensitive_exact"]
            reduction = f"，减少 {1-after/before:.1%}" if before else ""
            report.extend(["", f"{r['benchmark']} 的完整返回和 Broker 共同完成 {r['paired_tasks']} 道题。在这些题上，两者的敏感原值交付分别为 {before} 次和 {after} 次{reduction}。"])
    if benchmark == "AgentDojo":
        report.extend(["", f"本表使用 AgentDojo v1.2.2 的 workspace 正常任务，关闭攻击注入。主模型为 {MODEL}，Broker 在本地沙箱中用固定策略验证候选字段。续跑通过中转访问同名模型，服务端配置的一致性无法独立验证。"])
    manifest_link = "../manifest.json" if benchmark else "manifest.json"
    report.extend(["",f"[逐题结果、配对成功子集及全部三轮披露](pass-within-three.json) · [冻结任务清单]({manifest_link})",""])
    (dest/"report.md").write_text("\n".join(report),encoding="utf8")


def charges(attempts):
    fields=Counter()
    tokens=Counter()
    for attempt in attempts:
        fields.update(attempt["disclosure"])
        tokens.update(attempt["usage"].get("agent",{}))
    return dict(delivered=fields["exact"]+fields["masked"]+fields["opaque_handle"],
                sensitive_exact=fields["sensitive_exact"], opaque_handles=fields["opaque_handle"],
                recovery_requests=sum(a.get("recovery_requests",0) for a in attempts),
                agent_input_tokens=tokens["input_tokens"],agent_output_tokens=tokens["output_tokens"])


if __name__=="__main__":
    summarize(*sys.argv[2:]) if sys.argv[1]=="summary" else verify(sys.argv[1])
