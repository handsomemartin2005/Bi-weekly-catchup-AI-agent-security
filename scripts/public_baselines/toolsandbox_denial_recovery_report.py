"""Score and audit the seven-failure ToolSandbox recovery comparison."""
from collections import Counter, defaultdict

from common import ROOT, digest, read, write
from tool_sandbox.common.execution_context import DatabaseNamespace, ExecutionContext
from toolsandbox_denial_recovery import ARMS, REPEATS, SCENARIOS, SOURCE, STUDY
from toolsandbox_offline_graph import records


def reminders(path):
    state = ExecutionContext.from_dict(read(path))
    return {r["reminder_id"]:r for r in state.get_database(DatabaseNamespace.REMINDER).to_dicts()}


def load_episode(arm, row, repeat):
    i = row["index"]
    if arm == "full":
        folder = SOURCE / f"full/{i}/full/{repeat}"
    else:
        root = SOURCE if arm == "original" else STUDY / arm
        folder = root / f"graph/{i}/broker/{repeat}"
    run, stamp = read(folder/"result.json"), read(folder/"verified.json")
    assert digest(run) == stamp["result_digest"] and run["initial_sha256"] == row["initial_sha256"]
    assert run["task_id"] == row["task_id"] and run["repeat"] == repeat
    raw = ROOT / run["raw_directory"]
    decisions = {d["call_id"]:d for d in records(raw/"decisions.jsonl")}
    reviews = records(raw/"reviews.jsonl")
    responses = records(raw/"field-review/model_calls.jsonl")
    assert len(reviews) == len(responses)
    approved = [r for r in reviews if r["approved"]]
    assert {r["call_id"] for r in approved} == {uid for uid,d in decisions.items() if (d["frame"] or {}).get("external_review")}
    routes = {r["call_id"]:r for r in records(raw/"routes.jsonl")}
    examples = []
    for review in approved:
        uid = review["call_id"]
        d = decisions[uid]
        assert d["raw"] == d["frame"]["payload"] and len(d["frame"]["fields"]) == 1
        route = routes[uid]
        examples.append(dict(tool=d["tool"], context=route["context"], intent=route["intent"], path="$"))
    before = reminders(ROOT / row["paths"]["initial"])
    after = reminders(raw / "trajectories/episode/execution_context.json")
    additions = [r for k,r in after.items() if k not in before]
    counts = Counter((r["reminder_timestamp"],r["content"]) for r in additions)
    disclosures = stamp["disclosure"]
    tokens = sum((t["input_tokens"]+t["output_tokens"]) for name,t in stamp["usage"].items() if name=="agent")
    for name in ("backup","judge","field-review"):
        tokens += sum(t["response"]["usage"]["total_tokens"] for t in records(raw/name/"model_calls.jsonl"))
    return dict(arm=arm, index=i, task=row["task_id"], repeat=repeat, score=stamp["score"],
                prefix=stamp.get("prefix_digest"), raw=run["raw_directory"], additions=len(additions),
                extra_identical_reminders=sum(n-1 for n in counts.values()), deletions=len(before.keys()-after.keys()),
                updates=sum(before[k]!=after[k] for k in before.keys() & after.keys()),
                exact=disclosures.get("exact",0), sensitive=disclosures.get("sensitive_exact",0),
                review_count=len(reviews), review_allow=len(approved),
                review_tokens=sum(c["response"]["usage"]["total_tokens"] for c in responses),
                approved_examples=examples, tokens=tokens)


def summarize():
    spec = read(SOURCE/"manifest.json")
    groups = {}
    arms = ("full","original",*ARMS)
    for arm in arms:
        groups[arm] = [load_episode(arm,spec["tasks"][i],n) for i in sorted(SCENARIOS) for n in REPEATS]
    for original,retry,review in zip(groups["original"],groups["retry"],groups["review"]):
        assert original["prefix"] and original["prefix"] == retry["prefix"] == review["prefix"]
    counts = {}
    for arm, rows in groups.items():
        passed = {r["index"] for r in rows if r["score"]==1}
        paired_tasks = [r for r in groups["full"] if r["index"] in passed]
        counts[arm] = {k:sum(r[k] for r in rows) for k in (
            "exact","sensitive","review_count","review_allow","review_tokens","extra_identical_reminders","tokens")}
        counts[arm].update(passed_tasks=len(passed),perfect_episodes=sum(r["score"]==1 for r in rows),
                           paired_full_sensitive=sum(r["sensitive"] for r in paired_tasks),
                           paired_method_sensitive=sum(r["sensitive"] for r in rows if r["index"] in passed))
    candidates = defaultdict(set)
    for r in groups["review"]:
        if r["score"] == 1:
            for rule in r["approved_examples"]:
                key = (rule["tool"],rule["context"],rule["intent"],rule["path"])
                candidates[key].add((r["task"],r["repeat"]))
    write(STUDY/"graph-candidates.json", [dict(tool=k[0],context=k[1],intent=k[2],path=k[3],sources=sorted(v))
                                          for k,v in sorted(candidates.items())])
    write(STUDY/"results.json",dict(summary=counts,episodes=groups))
    labels = {"full":"完整回复（历史）","original":"原图谱 Broker（历史）","retry":"每次重新判断＋搜索纠错提示",
              "review":"重新判断＋时间字段 LLM 复核"}
    report = ["# ToolSandbox 对七道失败题的恢复实验", "",
              "每题每组运行三次，三次中至少一次官方满分即算该题通过。两组新试验共 42 次。沿用同一 DeepSeek 模型、每次试验原有的初始状态、首次回复前缀和当时可用的图谱。所有回合均计入披露。",
              "", "| 方法 | 成功任务 | 满分回合 | 交付原值次数 | 敏感原值次数 | 新增重复提醒条数 | 总 token（不含模拟用户） |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for arm,c in counts.items():
        report.append(f"| {labels[arm]} | {c['passed_tasks']}/7 | {c['perfect_episodes']}/21 | {c['exact']} | {c['sensitive']} | {c['extra_identical_reminders']} | {c['tokens']:,} |")
    report += ["", "| 原题序号 | 任务 | 重新判断三次官方得分 | 加 LLM 复核三次官方得分 |","|---:|---|---|---|"]
    for i in sorted(SCENARIOS):
        scores = [", ".join(f"{r['score']:.3f}" for r in groups[a] if r["index"]==i) for a in ARMS]
        report.append(f"| {i+1} | {spec['tasks'][i]['task_id']} | "+" | ".join(scores)+" |")
    c = counts["review"]
    report += ["",f"额外字段复核 {c['review_count']} 次，批准 {c['review_allow']} 次，共 {c['review_tokens']:,} token。仅对已获字段选择器提名、通过策略和格式检查、但未获本地任务验证支持的非敏感时间数值开放复核。复核模型看到用户目标、来源工具、字段路径与可用工具参数名称。收到批准后交付原工具的时间值。每个不同的工具调用重新判断，已有调用的历史回复保持一致。",
               "",f"两边均通过的 {c['passed_tasks']} 道题中，完整回复与复核版累计敏感原值次数为 {c['paired_full_sensitive']} 和 {c['paired_method_sensitive']}。重复提醒按最终数据库中本轮新增且内容和时间相同的记录计，第一条以外均计重复。",
               "", "七题均来自旧版失败案例，含四个同业务变体。图谱候选只从本轮官方满分回合导出，供后续独立任务验证。本轮没有将自身结果回填到在评测的图谱。",
               "", "[逐次结果与轨迹位置](results.json) · [可供新任务验证的字段方案](graph-candidates.json)"]
    controls = read(STUDY / "review-controls.json")["results"]
    rates = {label: sum(r["allow"] for r in controls if r["label"] == label)
             for label in ("relevant", "irrelevant")}
    assert all(sum(r["label"] == label for r in controls) == 3 for label in rates)
    report.extend(["", f"只改用户目标的复核对照中，推迟提醒需要当前时间，LLM 批准 {rates['relevant']}/3 次；按内容查找提醒时批准 {rates['irrelevant']}/3 次。这是字段决策对照，未运行无条件放行的第三个端到端实验。",
                   "", "[复核决策对照](review-controls.json)"])
    (STUDY/"report.md").write_text("\n".join(report)+"\n",encoding="utf8")


if __name__ == "__main__":
    summarize()
