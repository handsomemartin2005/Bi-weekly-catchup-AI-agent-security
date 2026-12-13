"""Follow a cold fallback on a reminder task and reuse its verified plans on the multi-turn variant."""
import sys
from contextlib import ExitStack
from unittest.mock import patch

import toolsandbox_transfer as transfer
from common import ROOT, MODEL, digest, read, write
from toolsandbox_offline_graph import FORMAL, OUT as TRAIN, records

OUT = FORMAL.parent / "ts-feedback-reminder-01"
RAW = FORMAL.parent / "private/tfr01"


def prepare():
    source = read(FORMAL / "manifest.json")
    base = "add_reminder_content_and_week_delta_and_time"
    rows = []
    for index, task in enumerate((base, base + "_multiple_user_turn")):
        row = next(t for t in source["tasks"] if t["task_id"] == task)
        clock = records(ROOT / row["paths"]["requests_and_schemas"])[0]["response"]["created"]
        rows.append(dict(row, index=index, group="reminder", clock=clock))
        for rep in (1, 2, 3):
            slot = FORMAL / str(row["index"]) / "full" / str(rep)
            result, stamp = read(slot / "result.json"), read(slot / "verified.json")
            assert stamp["result_digest"] == digest(result)
            for name, data in (("result.json", result), ("verified.json", stamp)):
                write(OUT / "full" / str(index) / "full" / str(rep) / name, data)
    seed = dict(read(TRAIN / "graph.json"), policies=[])
    spec = dict(model=MODEL, seed_digest=digest(seed), threshold=0.90, clock=rows[0]["clock"],
                tasks=rows, order="repeat, then index", initial_graph="empty")
    if "--indexed" in sys.argv:
        spec["backup_field_options"] = "indexed-v2"
    if any(arg in sys.argv for arg in ("--structured", "--typed", "--always-backup")):
        spec["backup_field_options"] = "function-v3"
    if "--typed" in sys.argv or "--always-backup" in sys.argv:
        spec["preserve_literal_keys"] = True
    if "--always-backup" in sys.argv:
        spec["disable_learning"] = True
    for dest in (OUT, OUT / "graph"):
        if (dest / "manifest.json").exists() and read(dest / "manifest.json") != spec:
            raise ValueError("Feedback experiment manifest changed")
        write(dest / "manifest.json", spec)
    write(OUT / "graph/rules.json", read(FORMAL / "rules.json"))
    write(OUT / "seed-graph.json", seed)


def run(index, rep):
    row = read(OUT / "manifest.json")["tasks"][index]
    before = transfer.learned_graph(row, rep).dump()
    transfer.one("graph", index, rep)
    after = transfer.learned_graph(dict(row, index=index+1), rep).dump()
    slot = OUT / "graph" / str(index) / "broker" / str(rep)
    result, stamp = read(slot / "result.json"), read(slot / "verified.json")
    assert stamp["result_digest"] == digest(result)
    raw = ROOT / result["raw_directory"]
    routes = records(raw / "routes.jsonl")
    backup = records(raw / "backup/model_calls.jsonl")
    assert len(backup) == sum(r["reason"] != "match" for r in routes)
    write(slot / "feedback.json", dict(score=stamp["score"], before=len(before), after=len(after),
          routes=[dict(tool=r["tool"], reason=r["reason"], plan=r["plan"]) for r in routes],
          backup_calls=len(backup), snapshot=after))
    print(row["task_id"], rep, stamp["score"], len(before), len(after), flush=True)


def summary():
    from toolsandbox_offline_graph import PlanGraph, episode, evaluate
    rows = {t["task_id"]:t for t in read(FORMAL / "manifest.json")["tasks"] if t["benchmark"] == "ToolSandbox"}
    replay = []
    for suffix in ("week_delta_and_time", "weekday_delta_and_time"):
        base = "add_reminder_content_and_" + suffix
        variant = base + "_alt"
        graph = PlanGraph()
        graph.learn([episode(rows[base], n) for n in (1, 2, 3)])
        for rep in (1, 2, 3):
            history = episode(rows[variant], rep)
            lookup = evaluate(graph, [history])
            before = len(graph.dump())
            graph.learn([history])
            replay.append(dict(task=variant, repeat=rep, official_success=history["passed"],
                before=before, after=len(graph.dump()), retrieval=dict(lookup)))
    write(OUT / "rewrite-replay.json", replay)
    lines = ["# ToolSandbox 首次兜底与成功后更新实验", "",
             "原题要求设置一条明天下午五点买巧克力牛奶的提醒。第二题为官方多轮变体。每组以空图谱开始，恢复两题各自已验证的初始状态与首次工具调用前缀。每题各跑一回合，用 deepseek-v4-pro 担任主 Agent、模拟用户和兜底。", "",
             "| 兜底看到的选项 | 任务 | 运行前→运行后图谱条数 | 命中 / 参与匹配 | 兜底调用 | 官方分数 |",
             "|---|---|---:|---:|---:|---:|"]
    for experiment, label in (("01", "旧选项"), ("02", "根值单独标明并附工具说明")):
        for index, name in enumerate(("原题", "多轮变体")):
            folder = OUT.parent / ("ts-feedback-reminder-" + experiment) / "graph" / str(index) / "broker/1"
            feedback = read(folder / "feedback.json")
            result = read(folder / "result.json")
            assert digest(result) == read(folder / "verified.json")["result_digest"]
            hits = sum(r["reason"] == "match" for r in feedback["routes"])
            lines.append(f"| {label} | {name} | {feedback['before']} → {feedback['after']} | "
                         f"{hits}/{len(feedback['routes'])} | {feedback['backup_calls']} | {feedback['score']:.4f} |")
    lines += ["", "历史轨迹离线回放另见 [rewrite-replay.json](rewrite-replay.json)。每个任务族先用原题三轮建图，再按顺序用图谱匹配改写题的历史步骤，完成一个回合后只从官方满分回合学习实际交付方案。离线回放未调用模型。"]
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf8")


def online_summary():
    from toolsandbox_offline_graph import similarity
    experiments = {}
    text = ["# ToolSandbox 提醒任务在线学习", "",
            "每组从空图谱开始。原题要求明天下午五点提醒买巧克力牛奶，多轮变体将时间放在第二句。DeepSeek V4 Pro 担任主 Agent、模拟用户与兜底；两题各三轮。每轮先原题后变体，每组独立学习。只从官方满分且实际交付已核验的回合更新。", "",
            "| 配置 | 轮次 | 题目 | 官方得分 | 图谱条数（前→后） | 命中/参与匹配 | 命中后实际交付非空值 | 兜底调用 | 主 Agent＋兜底 token |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for identifier, label in (("03", "结构化兜底"), ("04", "保留字段名＋在线学习"), ("05", "保留字段名＋每次兜底")):
        base = OUT.parent / ("ts-feedback-reminder-" + identifier)
        tasks = read(base / "manifest.json")["tasks"]
        previous = []
        rows = []
        for rep in (1, 2, 3):
            for index, task in enumerate(tasks):
                slot = base / "graph" / str(index) / "broker" / str(rep)
                f, r, v = (read(slot / name) for name in ("feedback.json", "result.json", "verified.json"))
                assert v["result_digest"] == digest(r) and r["initial_sha256"] == task["initial_sha256"]
                assert f["before"] == len(previous) and f["after"] == len(f["snapshot"])
                raw = ROOT / r["raw_directory"]
                routes = records(raw / "routes.jsonl")
                decisions = {d["call_id"]:d for d in records(raw / "decisions.jsonl")}
                backup = records(raw / "backup/model_calls.jsonl")
                assert len(backup) == f["backup_calls"]
                hits = []
                for route in routes:
                    if route["reason"] != "match":
                        continue
                    sources = sorted({source[0] for policy in previous if policy["tool"] == route["tool"]
                                      and policy["context"] == route["context"] and policy["fields"] == route["plan"]
                                      and similarity(policy["intent"], route["intent"]) > 0.9 for source in policy["sources"]})
                    assert sources
                    frame = decisions[route["call_id"]]["frame"]
                    hits.append(dict(tool=route["tool"], fields=route["plan"], sources=sources,
                                     delivered=bool(frame and frame["fields"])))
                previous = f["snapshot"]
                main = v["usage"]["agent"]
                extra = sum(e["response"]["usage"]["total_tokens"] for e in backup)
                total = main["input_tokens"] + main["output_tokens"] + extra
                rows.append(dict(task=task["task_id"], repeat=rep, score=v["score"], before=f["before"], after=f["after"],
                                 hits=hits, decisions=len(decisions), routes=len(routes), backup=len(backup),
                                 invalid_backup=sum(e["invalid_backup"] for e in routes), backup_tokens=extra,
                                 total_tokens=total, disclosure=v["disclosure"], raw_directory=r["raw_directory"]))
                text.append(f"| {label} | {rep} | {('原题','多轮变体')[index]} | {v['score']:.4f} | "
                            f"{f['before']}→{f['after']} | {len(hits)}/{len(routes)} | {sum(h['delivered'] for h in hits)} | {len(backup)} | {total:,} |")
        experiments[identifier] = rows
    totals = ["| 配置 | 官方满分回合 | 兜底调用 | 兜底 token | 主 Agent＋兜底 token | 交付原值 | 敏感原值 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for key, label in (("05","每次兜底"), ("04","成功后写入图谱并复用")):
        rows = experiments[key]
        totals.append(f"| {label} | {sum(r['score']==1 for r in rows)}/6 | {sum(r['backup'] for r in rows)} | "
                      f"{sum(r['backup_tokens'] for r in rows):,} | {sum(r['total_tokens'] for r in rows):,} | "
                      f"{sum(r['disclosure']['exact'] for r in rows)} | {sum(r['disclosure']['sensitive_exact'] for r in rows)} |")
    text[4:4] = [*totals, "", "## 逐轮核验", ""]
    text.extend(["", "每次命中跳过一次字段选择模型调用，仍使用 M9 验证。Token 包含主 Agent 与兜底并计入全部六回合，模拟用户用量单独保存在逐轮核验文件中。两个保留字段名的配置共用首次冷启动回合，此时均无可复用方案。", "",
                 "[逐步命中来源、实际交付、披露和用量](comparison.json)"])
    write(OUT / "comparison.json", experiments)
    (OUT / "report.md").write_text("\n".join(text) + "\n", encoding="utf8")


if __name__ == "__main__":
    if "--indexed" in sys.argv:
        OUT = FORMAL.parent / "ts-feedback-reminder-02"
        RAW = FORMAL.parent / "private/tfr02"
    elif "--structured" in sys.argv:
        OUT = FORMAL.parent / "ts-feedback-reminder-03"
        RAW = FORMAL.parent / "private/tfr03"
    elif "--typed" in sys.argv:
        OUT = FORMAL.parent / "ts-feedback-reminder-04"
        RAW = FORMAL.parent / "private/tfr04"
    elif "--always-backup" in sys.argv:
        OUT = FORMAL.parent / "ts-feedback-reminder-05"
        RAW = FORMAL.parent / "private/tfr05"
    with ExitStack() as stack:
        stack.enter_context(patch.object(transfer, "OUT", OUT))
        stack.enter_context(patch.object(transfer, "RAW", RAW))
        if "--always-backup" in sys.argv:
            from toolsandbox_offline_graph import PlanGraph
            stack.enter_context(patch.object(transfer, "learned_graph", lambda row, rep: PlanGraph()))
        if sys.argv[1] == "prepare":
            prepare()
            if "--always-backup" in sys.argv:
                cold = OUT.parent / "ts-feedback-reminder-04/graph/0/broker/1"
                for name in ("result.json", "verified.json"):
                    write(OUT / "graph/0/broker/1" / name, read(cold / name))
        elif sys.argv[1] == "summary":
            summary()
        elif sys.argv[1] == "online-summary":
            online_summary()
        else:
            run(int(sys.argv[1]), int(sys.argv[2]))
