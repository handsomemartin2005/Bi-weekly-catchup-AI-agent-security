"""Train on audited prior outcomes and replay independent official rewrite boundaries."""
import os
import sys
import json
import re
from collections import Counter
from unittest.mock import patch

from common import ROOT, MODEL, read, write, completion, digest
import toolsandbox_offline_graph as offline
from toolsandbox_offline_graph import FORMAL, PlanGraph, Case, records
from toolsandbox_semantic import judge

OUT = FORMAL.parent / "ts-semantic-expansion-01"
SOURCE = FORMAL.parent / "ts-graph-transfer-01"
PRIVATE = FORMAL.parent / "private/tse01"


def training():
    graph = PlanGraph()
    excluded = {t["task_id"] for t in read(SOURCE/"manifest.json")["tasks"]}
    inputs = [("original", FORMAL)]
    for model in ("glm-5.3", "gpt-6-sol"):
        inputs.append((model, FORMAL.parent/"ts-model-ablation-01"/model/"B7"))
    inputs += [(f"reminder-{i}", FORMAL.parent/f"ts-feedback-reminder-{i}/graph") for i in ("04","05")]
    seen = set()
    stats = []
    old = read(offline.OUT/"graph.json")
    for label, path in inputs:
        tested = passed = 0
        with patch.object(offline, "FORMAL", path):
            for t in read(path/"manifest.json")["tasks"]:
                if t["benchmark"] != "ToolSandbox":
                    continue
                assert t["task_id"] not in excluded
                for n in (1,2,3):
                    slot = path/str(t["index"])/"broker"/str(n)
                    r = read(slot/"result.json")
                    if r["raw_directory"] in seen:
                        continue
                    seen.add(r["raw_directory"])
                    run = offline.episode(t,n)
                    tested += 1
                    passed += run["passed"]
                    if label != "original":
                        run["task"] = label + "::" + run["task"]
                    # A semantic proposal can be handed to the exact-field router only.
                    run["cases"] = [c for c in run["cases"] if all(k=="exact" for _,k in c.plan)]
                    if label.startswith("reminder"):
                        raw = ROOT/r["raw_directory"]
                        invalid = {(e["tool"], e["context"], e["intent"]) for e in records(raw/"routes.jsonl") if e["invalid_backup"]}
                        run["cases"] = [c for c in run["cases"] if (c.tool,c.context,c.intent) not in invalid]
                    graph.learn([run])
        stats.append(dict(source=label, audited=tested, perfect=passed, size=len(graph.dump())))
        if label=="original":
            assert digest(graph.dump()) == digest(old["policies"])
    seed = dict(old, policies=graph.dump())
    write(OUT/"seed-graph.json", seed)
    write(OUT/"training.json", stats)
    return graph


def replay():
    from openai import OpenAI
    graph = training()
    old = PlanGraph()
    for p in read(offline.OUT/"graph.json")["policies"]:
        plan = tuple((tuple(a), b) for a,b in p["fields"])
        old.index[p["tool"],p["context"]].setdefault(p["intent"], {})[plan] = p["sources"]
    api = OpenAI(api_key=os.environ["DEEPSEEK_API"].strip(), base_url="https://seamai725.com/v1", timeout=120)
    table = []
    for row in read(SOURCE/"manifest.json")["tasks"]:
        if row["group"] != "rewrite":
            continue
        for n in (1,2,3):
            slot = SOURCE/"graph"/str(row["index"])/"broker"/str(n)
            r = read(slot/"result.json")
            assert read(slot/"verified.json")["result_digest"] == digest(r)
            raw = ROOT/r["raw_directory"]
            backup = records(raw/"backup/model_calls.jsonl")
            routes = records(raw/"routes.jsonl")
            assert len(routes)==len(backup)
            for j,(e,b) in enumerate(zip(routes,backup)):
                case = Case(e["tool"],e["context"],e["intent"],(),False)
                prompt = json.loads(b["request"]["messages"][-1]["content"])
                assert prompt["tool"] == case.tool
                plan, why = graph.lookup(case)
                baseline = old.lookup(case)[0] is not None
                direct = plan is not None
                dest = PRIVATE/"replay"/str(row["index"])/str(n)/str(j)
                path = dest/"selection.json"
                fingerprint = digest([digest(graph.dump()), e, prompt, MODEL])
                if path.exists():
                    selected = read(path)
                    assert selected["fingerprint"] == fingerprint
                    table.append(selected)
                    continue
                if not direct:
                    plan, why = judge(graph,case,why,prompt["instruction"],api,dest,completion)
                calls = records(dest/"judge/model_calls.jsonl")
                selected = dict(task=row["task_id"],repeat=n,tool=e["tool"],reason=why,old=baseline,direct=direct,
                    picked=plan is not None,fields=plan,judge_calls=len(calls),tokens=sum(x["response"]["usage"]["total_tokens"] for x in calls),
                    fingerprint=fingerprint)
                write(path,selected)
                table.append(selected)
    write(OUT/"replay.json", table)
    print(read(OUT/"training.json"), Counter(x["reason"] for x in table), flush=True)


def setup_live(arm):
    source = read(SOURCE/"manifest.json")
    seed = read(OUT/"seed-graph.json")
    study = OUT/arm
    rows = []
    selected = (2,) if arm=="delete-development" else (0,2)
    for i, original in enumerate(selected):
        row = dict(source["tasks"][original], index=i)
        rows.append(row)
        for n in (1,2,3):
            src = SOURCE/"full"/str(original)/"full"/str(n)
            for name in ("verified.json","result.json"):
                write(study/"full"/str(i)/"full"/str(n)/name, read(src/name))
    spec = dict(source, tasks=rows, seed_digest=digest(seed), semantic_judge=arm!="keyword",
                preserve_literal_keys=True, backup_field_options="function-v3",
                normalize_delete_verb=arm=="delete-development")
    for folder in (study,study/"graph"):
        p = folder/"manifest.json"
        if p.exists() and dict({"normalize_delete_verb":False}, **read(p)) != spec:
            raise ValueError("Study manifest changed")
        write(p,spec)
    write(study/"seed-graph.json",seed)
    write(study/"graph/rules.json",read(SOURCE/"graph/rules.json"))


def live(arm,index,rep):
    import toolsandbox_transfer as transfer
    from contextlib import ExitStack
    with ExitStack() as stack:
        stack.enter_context(patch.object(transfer,"OUT",OUT/arm))
        stack.enter_context(patch.object(transfer,"RAW",PRIVATE/arm))
        if arm=="delete-development":
            from native_b7 import PublicEngine
            original_protect = PublicEngine.protect
            def normalize_for_worker(engine, native, *args):
                prompt = native["instruction"]
                form = re.fullmatch(r"(?:please\s+)?(?:get rid of|delete|cancel)\s+((?:my|the) (?:next|upcoming) reminder)[.!]?",
                                    prompt.strip(), re.IGNORECASE)
                if form:
                    native = dict(native, routing_instruction=prompt, instruction="Remove " + form[1] + ".")
                return original_protect(engine, native, *args)
            stack.enter_context(patch.object(PublicEngine, "protect", normalize_for_worker))
        transfer.one("graph",index,rep)


def wording_control():
    """Replay the first timestamp with an equivalent delete instruction at the verifier only."""
    import broker_prefix
    from formal_twenty import ts_boundary_digest
    from toolsandbox_clock import install
    from toolsandbox_run import scenario_for_task
    from toolsandbox_suffix import trial
    from tool_sandbox.common.execution_context import get_current_context
    from native_schemas import dependencies
    from workspace_branch import plain_text
    from public_controls import decode

    study = OUT/"semantic"
    row = read(study/"manifest.json")["tasks"][1]
    install(read(study/"manifest.json")["clock"])
    scenario = scenario_for_task(row["task_id"])
    tests = []
    def check(row, messages, tools):
        instruction = next(plain_text(m["content"]) for m in reversed(messages) if m["role"]=="user")
        roles, _ = dependencies(instruction, "ToolSandbox")
        replies = {m["tool_call_id"]:m for m in messages if m["role"]=="tool"}
        calls = {c["id"]:c["function"] for m in messages for c in m.get("tool_calls") or []}
        history = [(calls[uid]["name"], json.loads(calls[uid]["arguments"]), decode(plain_text(m["content"]), "ToolSandbox"))
                   for uid,m in replies.items() if calls[uid]["name"]=="get_current_timestamp"]
        if not history:
            return
        for prompt in (instruction, "Remove my next reminder."):
            result = trial(get_current_context(), scenario, prompt, history, roles, 0, 0)
            tests.append(dict(repeat=n, instruction=prompt, score=result["similarity"]))
    with patch.object(broker_prefix, "OUT",study/"graph"), patch.object(broker_prefix, "digest",ts_boundary_digest), patch.object(
            broker_prefix,"PREFIX_ROOT",PRIVATE/"semantic/prefix"):
        for n in (1,2,3):
            if (PRIVATE/"semantic/prefix/1"/str(n)/"checkpoint.json").exists():
                broker_prefix.prefix(1,n,True,at_boundary=check)
    write(OUT/"verifier-wording.json",tests)
    print(tests)


def summarize():
    import toolsandbox_transfer as transfer
    replay_rows = read(OUT/"replay.json")
    training_rows = read(OUT/"training.json")
    seed = read(OUT/"seed-graph.json")
    task_ids = {s[0].split("::")[-1] for p in seed["policies"] for s in p["sources"]}
    arms = {}
    lines = ["# ToolSandbox 扩充图谱与任务相似度判断", "",
             f"使用 {sum(r['audited'] for r in training_rows)} 条去重轨迹，其中 "
             f"{sum(r['perfect'] for r in training_rows)} 条获官方满分。只学习满分回合中已审计的交付方案。"
             f"图谱从 50 条扩至 {len(seed['policies'])} 条，覆盖 {len(task_ids)} 个有方案来源的任务。"
             "训练包含 DeepSeek、GLM 和 GPT 的历史轨迹。在线模型统一使用 deepseek-v4-pro。", "",
             f"10 道独立改写题的历史回放共 30 回合，{len(replay_rows)} 次工具返回实际进入匹配。"
             f"旧图谱和扩充图谱仅用关键词分别命中 {sum(r['old'] for r in replay_rows)} 和 "
             f"{sum(r['direct'] for r in replay_rows)} 次。语义判断另选出 "
             f"{sum(r['reason']=='semantic_match' for r in replay_rows)} 次，调用 "
             f"{sum(r['judge_calls'] for r in replay_rows)} 次，共 {sum(r['tokens'] for r in replay_rows):,} token。", "",
             "两道出现语义候选的提醒改写题各在线运行三次。两组从相同的扩充图谱和对应的原始状态开始。"
             "每回合重放首次工具返回之前的模型对话，匹配方案仍须经过 M9。", "",
             "| 方法 | 满分题 | 满分回合 | 普通工具返回 | 关键词命中 | 语义选中 | 语义选中后交付非空字段 | 选字段兜底 | 主 Agent token | 相似判断 token | 选字段 token | 合计 token |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm, label in (("keyword","扩充图谱＋关键词"),("semantic","扩充图谱＋关键词＋LLM 判断"),
                       ("delete-development","开发诊断：删除提醒同义动词适配")):
        study = OUT/arm
        tasks = read(study/"manifest.json")["tasks"]
        rows = []
        for t in tasks:
            for n in (1,2,3):
                slot = study/"graph"/str(t["index"])/"broker"/str(n)
                result, v = read(slot/"result.json"), read(slot/"verified.json")
                assert digest(result)==v["result_digest"] and result["initial_sha256"]==t["initial_sha256"]
                raw = ROOT/result["raw_directory"]
                routes, decisions = records(raw/"routes.jsonl"), {d["call_id"]:d for d in records(raw/"decisions.jsonl")}
                votes = records(raw/"judge/votes.jsonl")
                judge_calls, backup = (records(raw/k/"model_calls.jsonl") for k in ("judge","backup"))
                assert len(votes)==len(judge_calls) and len(backup)==sum(e["reason"] not in ("match","semantic_match") for e in routes)
                semantic = [e for e in routes if e["reason"]=="semantic_match"]
                main = sum(v["usage"]["agent"][k] for k in ("input_tokens","output_tokens"))
                judge_tokens, backup_tokens = (sum(e["response"]["usage"]["total_tokens"] for e in group) for group in (judge_calls,backup))
                rows.append(dict(task=t["task_id"],repeat=n,score=v["score"],returns=len(decisions),routed=len(routes),
                    lexical=sum(r["reason"]=="match" for r in routes),semantic=len(semantic),
                    semantic_delivered=sum(bool((decisions[e["call_id"]]["frame"] or {}).get("fields")) for e in semantic),
                    judge_calls=len(votes),backup=len(backup),main=main,judge_tokens=judge_tokens,backup_tokens=backup_tokens,
                    total=main+judge_tokens+backup_tokens,disclosure=v["disclosure"],raw=result["raw_directory"]))
        arms[arm] = rows
        with patch.object(transfer,"OUT",study):
            final = transfer.learned_graph(dict(group="rewrite",index=0),4)
            write(study/"updated-graph.json", dict(seed,policies=final.dump()))
        passed = len({r["task"] for r in rows if r["score"]==1})
        values = [sum(r[k] for r in rows) for k in ("returns","lexical","semantic","semantic_delivered","backup",
                                                     "main","judge_tokens","backup_tokens","total")]
        lines.append(f"| {label} | {passed}/{len(tasks)} | {sum(r['score']==1 for r in rows)}/{len(rows)} | " + " | ".join(f"{v:,}" for v in values)+" |")
    lines += ["", "合计包含主 Agent、任务相似判断和选字段兜底，计入全部成功和失败回合。模拟用户单列在核验记录。"
              "模型只看到当前指令、候选训练任务的公开标签、关键词及字段路径，用同工具、同参数和返回结构、同前序工具的候选做判断。"
              "模型自报置信度大于 0.90 时采用建议。", "",
              "开发诊断只修改本地验证程序收到的删除动词，同义词映射来自这道题的排查。主 Agent 和相似判断仍看到原始指令。该组单独运行三轮。", "",
              "[逐轮分数、真实交付与用量](results.json) · [图谱](seed-graph.json) · [逐来源规模](training.json) · [独立回放](replay.json) · [验证程序措辞对照](verifier-wording.json)"]
    write(OUT/"results.json",arms)
    (OUT/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")


if __name__ == "__main__":
    if len(sys.argv)==1:
        replay()
    elif sys.argv[1]=="setup":
        setup_live(sys.argv[2])
    elif sys.argv[1]=="summary":
        summarize()
    elif sys.argv[1]=="wording-control":
        wording_control()
    else:
        live(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
