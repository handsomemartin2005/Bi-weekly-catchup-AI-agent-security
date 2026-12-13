"""Summarize verified matched-pair results with episode and unique-task denominators."""
import csv
from collections import Counter
from pathlib import Path
from statistics import median

from common import ROOT, read, write
from toolsandbox_offline_graph import records

BASE=ROOT/"benchmarks/results/toolsandbox-matched-full-01"


def metrics(folder):
    result=read(folder/"summary.json")
    slot=next((folder/"graph").glob("*/broker/*/result.json"))
    raw=ROOT/read(slot)["raw_directory"]
    routes=records(raw/"routes.jsonl")
    usage=result["usage"]
    found=[r for r in routes if r["reason"]=="match"]
    assert Counter(r["reason"] for r in routes)==result["routes"]
    assert len(routes)-len(found)==usage.get("backup",{}).get("calls",0)
    selector_events = records(raw/"backup"/"model_calls.jsonl")
    selector_tokens = sum(e["response"]["usage"]["prompt_tokens"] + e["response"]["usage"]["completion_tokens"] for e in selector_events)
    assert len(selector_events) == len(routes)-len(found) and not records(raw/"judge"/"model_calls.jsonl")
    assert selector_tokens == sum(usage.get("backup",{}).get(k,0) for k in ("input_tokens","output_tokens"))
    return dict(success=result["success"], hits=len(found), nonempty_hits=sum(bool(r["plan"]) for r in found),
                routes=len(routes), selector=usage.get("backup",{}).get("calls",0),
                selector_tokens=selector_tokens,
                calls=sum(u["calls"] for u in usage.values()),
                tokens=sum(u["input_tokens"]+u["output_tokens"] for u in usage.values()),
                sensitive=result["sensitive_exact"], seconds=result["elapsed"], trials=result["trials"])


def aggregate(rows):
    return {arm:{key:sum(row[f"{arm}_{key}"] for row in rows)
                 for key in ("success","hits","nonempty_hits","routes","selector","selector_tokens","calls","tokens","sensitive","seconds","trials")}
            for arm in ("with","without")}


def report():
    inventory=read(BASE/"inventory.json")
    rows=[]
    for n,entry in enumerate(inventory):
        folder=BASE/f"{n:03}"
        sel=read(folder/"selection.json")
        a,b=[read(folder/arm/"summary.json") for arm in ("with","without")]
        for key in ("initial","task","prefix","model"):
            assert a[key]==b[key]
        assert a["task"]==entry["task"] and a["initial"]==entry["initial"]
        row=dict(id=n,task=a["task"],source=entry["source"],historic_model=entry["model"],
                 historic_hits=entry["hits"],historic_nonempty_hits=entry["nonempty"],
                 graph_size=len(sel["policies"]))
        for arm in ("with","without"):
            row.update({f"{arm}_{k}":v for k,v in metrics(folder/arm).items()})
        rows.append(row)
    with (BASE/"pairs.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    both=[r for r in rows if r["with_success"] and r["without_success"]]
    matched=[r for r in both if r["with_hits"]]
    outcomes=Counter((r["with_success"],r["without_success"]) for r in rows)
    tasks={r["task"] for r in rows}
    task_rows=[]
    for task in sorted(tasks):
        sample=[r for r in rows if r["task"]==task]
        data=aggregate(sample)
        task_rows.append(dict(task=task,pairs=len(sample),with_pass=data["with"]["success"],
                              without_pass=data["without"]["success"],with_hits=data["with"]["hits"],
                              common=sum(r["with_success"] and r["without_success"] for r in sample)))
    summary=dict(pairs=len(rows),tasks=len(tasks),historic_hits=sum(r["historic_hits"] for r in rows),
                 historic_nonempty_hits=sum(r["historic_nonempty_hits"] for r in rows),
                 with_only=outcomes[True,False],without_only=outcomes[False,True],neither=outcomes[False,False],
                 both=len(both),both_tasks=len({r["task"] for r in both}),both_with_hits=len(matched),
                 actual_hit_episodes=sum(bool(r["with_hits"]) for r in rows),all=aggregate(rows),
                 common_success=aggregate(both),common_success_with_hits=aggregate(matched),by_task=task_rows)
    write(BASE/"summary.json",summary)
    lines=["# ToolSandbox 直接复用字段方案的全量配对实验","",
           f"从本次冻结的归档中选出 {len(rows)} 个历史验收满分、实际直接命中过字段方案的回合，覆盖 {len(tasks)} 道任务。历史任务重复、不同训练快照和诊断配置分别保留。每个回合用同一初态、业务时钟、GPT 前缀和 gpt-6-sol 分别运行有图与无图。图谱使用该回合开始前可用的字段方案；两个实验组都使用当前原生 Broker 和沙箱。","",
           "## 字段选择环节","",
           "每收到一次需要选字段的工具回复，记录一次决策。直接命中在本地完成，计 0 次选字段 GPT 调用和 0 个模型 token。需要 GPT 选字段时，按其请求记录累加输入和输出 token。降幅统一以同一批无图配对的选字段用量为分母。","",
           "| 配对范围 | 决策数（有图／无图） | GPT 调用（无图 → 有图） | 调用降幅 | 选字段 token（无图 → 有图） | token 降幅 |",
           "|---|---:|---:|---:|---:|---:|"]
    for name,sample in (("全部",rows),("共同成功",both),("共同成功且本轮命中",matched)):
        data=aggregate(sample)
        a,b=data["with"],data["without"]
        def reduction(key):
            return f"{1-a[key]/b[key]:.2%}" if b[key] else "—"
        lines.append(f"| {name}（{len(sample)} 对） | {a['routes']}／{b['routes']} | {b['selector']} → {a['selector']} | {reduction('selector')} | {b['selector_tokens']:,} → {a['selector_tokens']:,} | {reduction('selector_tokens')} |")
    lines.extend(["","## 任务完成与端到端开销","",
           "空字段方案表示这次回复可以暂缓交付所有字段。模型在首个工具回复之前终止的回合也计入任务分母。下表模型用量包括主模型、模拟用户和选字段调用。耗时是回放共同前缀至验收的墙钟时间，受并行服务负载影响。","",
           "| 范围 | 组别 | 回合数 | 通过 | 选字段调用 | 全部调用 | 总 token | 敏感原值交付 | 平均耗时（秒） |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"])
    for name,sample in (("全部",rows),("共同成功",both),("共同成功且实际复用",matched)):
        ds=aggregate(sample)
        for arm,label in (("with","有图"),("without","无图")):
            v=ds[arm]
            lines.append(f"| {name} | {label} | {len(sample)} | {v['success']} | {v['selector']} | {v['calls']} | {v['tokens']:,} | {v['sensitive']} | {v['seconds']/len(sample):.1f} |" if sample else f"| {name} | {label} | 0 | — | — | — | — | — | — |")
    lines.extend(["","## 各任务","","| 任务 | 配对回合 | 有图通过 | 无图通过 | 共同通过 | 有图直接命中次数 |","|---|---:|---:|---:|---:|---:|"])
    for r in task_rows:
        lines.append(f"| {r['task']} | {r['pairs']} | {r['with_pass']} | {r['without_pass']} | {r['common']} | {r['with_hits']} |")
    (BASE/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    report()
