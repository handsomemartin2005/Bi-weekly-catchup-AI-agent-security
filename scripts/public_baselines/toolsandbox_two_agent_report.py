"""Verify recipient-specific provider messages and summarize the paired pilot."""
import json
import re
from statistics import median

from common import ROOT, digest, read, write
from toolsandbox_offline_graph import records
from toolsandbox_two_agent import STUDY, RAW
from workspace_branch import plain_text


def inspect(row, arm, n):
    method = "broker" if arm == "graph" else "full"
    slot = STUDY / arm / str(row["index"]) / method / str(n)
    r, v = read(slot/"result.json"), read(slot/"verified.json")
    assert digest(r)==v["result_digest"] and r["initial_sha256"]==row["initial_sha256"]
    raw = ROOT/r["raw_directory"]
    notes = records(raw/"handoffs.jsonl")
    readers = records(raw/"reader/model_calls.jsonl")
    executors = records(raw/"executor/model_calls.jsonl")
    assert len(notes)==len(readers)
    delivery_log = "broker-disclosure.jsonl" if arm=="graph" else "disclosure.jsonl"
    delivered = {e["call_id"]:e["fields"] for e in records(raw/delivery_log)}
    wires = {}
    for e in executors:
        for msg in e["request"]["messages"]:
            if msg["role"]=="tool":
                text = plain_text(msg["content"])
                assert wires.setdefault(msg["tool_call_id"],text)==text
    assert set(wires)==set(delivered)=={h["uid"] for h in notes}
    reader_exact = executor_exact = 0
    for h,e in zip(notes,readers):
        body = json.loads(e["request"]["messages"][-1]["content"])
        assert body["reply"]==h["view"] and body["tool"]==h["tool"]
        assert h["note"]==(e["response"]["choices"][0]["message"]["content"] or "")
        assert wires[h["uid"]]=="Reader handoff: "+h["note"]
        for f in delivered[h["uid"]]:
            if f["sensitive"] and f["kind"]=="exact":
                reader_exact += 1
                value = str(f["delivered"])
                if re.search(r"(?<!\w)"+re.escape(value)+r"(?!\w)",h["note"]):
                    executor_exact += 1
    assert reader_exact==v["disclosure"].get("sensitive_exact",0)
    clock = raw/"wall.json"
    return dict(task=row["task_id"],rep=n,score=v["score"],reader_exact=reader_exact,
                executor_exact=executor_exact,handoffs=len(notes),raw=r["raw_directory"],
                seconds=read(clock)["from_first_tool_seconds"] if clock.exists() else None)


def report():
    cases = read(STUDY/"manifest.json")["tasks"]
    data = {arm:[inspect(row,arm,n) for row in cases for n in (1,2,3)] for arm in ("full","graph")}
    passed = {
        arm: {r["task"] for r in episodes if r["score"] == 1}
        for arm, episodes in data.items()
    }
    shared = passed["full"] & passed["graph"]
    def exposure(episodes, tasks):
        subset = [r for r in episodes if r["task"] in tasks]
        return {key: sum(r[key] for r in subset) for key in ("reader_exact", "executor_exact")}
    cohorts = {
        name: {"tasks": sorted(tasks), **{a: exposure(data[a], tasks) for a in data}}
        for name, tasks in (("baseline_qualified", passed["full"]), ("paired_success", shared))
    }
    times = [(a["seconds"],b["seconds"]) for a,b in zip(data["full"],data["graph"])
             if a["seconds"] is not None and b["seconds"] is not None]
    worker = [e["seconds"] for log in (RAW/"timings").glob("*.jsonl") for e in records(log)]
    result = dict(episodes=data, cohorts=cohorts, passed_tasks={a: sorted(tasks) for a,tasks in passed.items()},
                  paired_timed=len(times), medians_seconds=[median(x) for x in zip(*times)],
                  median_paired_delta=median(b-a for a,b in times), timed_worker_batches=len(worker),
                  median_worker_batch_seconds=median(worker) if worker else None)
    write(STUDY/"results.json",result)
    labels = ("联系人姓名","按指定时间创建提醒","删除下一条提醒")
    lines = ["# ToolSandbox 双 Agent 对照", "",
             "两个 deepseek-v4-pro 使用独立上下文。阅读者获取工具回复并写出交接，执行者读取交接后决定下一步。两组分别使用完整工具回复和固定的 86 条方案图谱，并共用每次进入首个工具返回前的执行前缀。",
             "", "| 任务 | 完整回复三次分数 | 图谱 Broker 三次分数 |","|---|---|---|"]
    for row,label in zip(cases,labels):
        columns = [", ".join(f'{r["score"]:.3f}' for r in data[a] if r["task"]==row["task_id"]) for a in data]
        lines.append(f"| {label} | "+" | ".join(columns)+" |")
    lines += ["","| 组别 | 满分回合 | 阅读者收到的敏感原值 | 交接中转给执行者的敏感原值 | 交接次数 |",
              "|---|---:|---:|---:|---:|"]
    for a,label in (("full","完整回复"),("graph","图谱 Broker")):
        group = data[a]
        lines.append(f'| {label} | {sum(r["score"]==1 for r in group)}/9 | '
                     + " | ".join(str(sum(r[k] for r in group)) for k in ("reader_exact","executor_exact","handoffs"))+" |")
    qualified = cohorts["baseline_qualified"]
    lines += ["", f"按每题三次至少一次官方满分统计，完整回复通过 {len(passed['full'])}/{len(cases)} 题，"
              f"Broker 通过 {len(passed['graph'])}/{len(cases)} 题。完整回复通过的题中，Broker 保住 {len(shared)}/{len(passed['full'])} 题。",
              f"在全部基线合格题的三次运行中，完整回复与 Broker 交接给执行者的敏感原值分别为 "
              f"{qualified['full']['executor_exact']} 和 {qualified['graph']['executor_exact']} 次。"]
    if not shared:
        lines.append("本次没有两组都通过的题目，成功条件下的披露减少率无可用分母。")
    lines += ["","按每条工具返回的首次交付计数。转交数量按已交付字段原值在对应交接文本中逐字出现计算，不含改写或推断。"
              "两角色使用同一模型服务。该数衡量上下文之间的数据传播。", "",
              f'同起点计时从第一次工具回复开始，到官方任务结束。{len(times)} 对有双侧记录，完整回复和 Broker 的中位耗时依次为 '
              + "、".join(f"{x:.1f} 秒" for x in result["medians_seconds"])
              + f'，配对耗时差中位数为 {result["median_paired_delta"]:+.1f} 秒。',
              "", "三道题分别覆盖联系人查询、提醒创建和提醒删除。两道提醒题选自单 Agent 的失败案例，本次用于检验交接能否挽回任务。",
              "", "[逐回合证据与计时](results.json)"]
    (STUDY/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__=="__main__":
    report()
