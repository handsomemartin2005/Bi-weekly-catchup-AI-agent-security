"""Audit model-role assignments, ToolSandbox scores, disclosure and measured latencies."""
from collections import Counter
from statistics import median
from unittest.mock import patch

from openai.types.chat import ChatCompletion
from common import ROOT, digest, read, write
import toolsandbox_two_agent_report as team_audit
from toolsandbox_role_comparison import MODELS, OUT, RAW, LIVE_TASKS, decision
from toolsandbox_denial_recovery import STUDY as RECOVERY, SOURCE
from toolsandbox_offline_graph import records


def judge_results():
    cases=read(RAW/"cases.json")
    assert digest(cases)==read(OUT/"design.json")["case_digest"]
    counts={}
    all_decisions={}
    for model in MODELS:
        rows=[]
        for i,case in enumerate(cases):
            r=read(RAW/"votes"/model/f"{i}.json")
            ref=case["request"]
            assert r["case_digest"]==digest(case) and r["request"]["model"]==r["response"]["model"]==model
            assert all(ref[k]==r["request"][k] for k in ("messages","tools","tool_choice","temperature","max_tokens"))
            assert r["seconds"]>0 and r["decision"]==decision(case,ChatCompletion(**r["response"]))
            rows.append(dict(kind=case["kind"],vote=r["decision"],seconds=r["seconds"],
                             tokens=r["response"]["usage"]["total_tokens"]))
        all_decisions[model]=rows
        counts[model]={}
        for kind in ("field","semantic","relevant","irrelevant"):
            sub=[r for r in rows if r["kind"]==kind]
            counts[model][kind]=dict(n=len(sub),counts=dict(Counter(r["vote"] for r in sub)),
                                     median_seconds=median(r["seconds"] for r in sub),tokens=sum(r["tokens"] for r in sub))
    return counts,all_decisions


def checked(folder, main, judge):
    r,v=read(folder/"result.json"),read(folder/"verified.json")
    assert v["result_digest"]==digest(r) and v["score"]==r["evaluation"]["similarity"] and r["model"]==main
    raw=ROOT/r["raw_directory"]
    for e in records(raw/"model_calls.jsonl"):
        expected=main if e["role"].lower()=="agent" else MODELS[0]
        assert e["request"]["model"]==e["response"]["model"]==expected
    for path,expected in (("backup",MODELS[0]),("field-review",judge)):
        for e in records(raw/path/"model_calls.jsonl"):
            assert e["request"]["model"]==e["response"]["model"]==expected
    return dict(task=r["task_id"],rep=r["repeat"],state=r["initial_sha256"],score=v["score"],
                prefix=v.get("prefix_digest"),sensitive=v["disclosure"].get("sensitive_exact",0),
                reviews=len(records(raw/"reviews.jsonl")),raw=r["raw_directory"])


def model_study():
    trials={}
    for model in MODELS:
        for mode in ("main_full","main_review","judge_review"):
            if model==MODELS[0]:
                root=SOURCE/"full" if mode=="main_full" else RECOVERY/"review/graph"
            elif mode=="judge_review":
                root=OUT/"live"/model/"review/graph"
            else:
                root=OUT/"main"/model/"review"/("full" if mode=="main_full" else "graph")
            method="full" if mode=="main_full" else "broker"
            main=MODELS[0] if mode=="judge_review" else model
            judge=model if mode=="judge_review" else MODELS[0]
            trials[model,mode]=[checked(root/str(i)/method/str(n),main,judge) for i in LIVE_TASKS for n in (1,2,3)]
    for mode in ("main_full","main_review","judge_review"):
        for pos,base in enumerate(trials[MODELS[0],mode]):
            for m in MODELS[1:]:
                other=trials[m,mode][pos]
                assert (base["task"],base["rep"],base["state"])==(other["task"],other["rep"],other["state"])
                if mode=="judge_review":
                    assert base["prefix"]==other["prefix"]
    return {m:{mode:trials[m,mode] for mode in ("main_full","main_review","judge_review")} for m in MODELS}


def similarity_study():
    from toolsandbox_similarity_swap import SOURCE as archived, INDICES
    arms={}
    for m in MODELS:
        base = archived if m==MODELS[0] else OUT/"similarity"/m
        rows=[]
        for i in INDICES:
            for n in (1,2,3):
                r=checked(base/f"graph/{i}/broker/{n}",MODELS[0],MODELS[0])
                votes=records(ROOT/r["raw"]/"judge/model_calls.jsonl")
                assert all(e["request"]["model"]==e["response"]["model"]==m for e in votes)
                routes=records(ROOT/r["raw"]/"routes.jsonl")
                r.update(judge_calls=len(votes),matches=sum(v["reason"]=="semantic_match" for v in routes))
                rows.append(r)
        arms[m]=rows
    for m in MODELS[1:]:
        assert all((a["state"],a["prefix"],a["task"],a["rep"])==(b["state"],b["prefix"],b["task"],b["rep"])
                   for a,b in zip(arms[MODELS[0]],arms[m]))
    return arms


def paired_times(pairs):
    a,b=zip(*pairs)
    ds=sorted(y-x for x,y in pairs)
    return dict(pairs=len(ds),full=median(a),broker=median(b),delta=median(ds),slower=sum(d>0 for d in ds))


def team_study():
    study=OUT/"two-agent"
    rows=read(study/"manifest.json")["tasks"]
    result={}
    shared_root=RAW/"two-agent"
    with patch.object(team_audit,"STUDY",study):
        for arm in ("full","graph"):
            episodes=[]
            for row in rows:
                for n in (1,2,3):
                    r=team_audit.inspect(row,arm,n)
                    folder=ROOT/r["raw"]
                    for role in ("reader","executor","field-review","backup"):
                        for e in records(folder/role/"model_calls.jsonl"):
                            assert e["request"]["model"]==e["response"]["model"]==MODELS[0]
                    r["provider_seconds"]={role:sum(e["seconds"] for e in records(folder/role/"api-seconds.jsonl"))
                                           for role in ("reader","executor","field-review","backup")}
                    if arm=="graph":
                        timing=records(shared_root/f"broker-timing/{row['index']}-{n}.jsonl")
                        uids={e["call_id"] for e in records(folder/"decisions.jsonl")}
                        assert set(e["call_id"] for e in timing)==uids
                        r["protect_seconds"]=sum(t["seconds"] for t in timing)
                        r["review_count"]=len(records(folder/"reviews.jsonl"))
                    episodes.append(r)
            result[arm]=episodes
    pairs=[(a,b) for a,b in zip(result["full"],result["graph"]) if a["handoffs"] and b["handoffs"]]
    assert all(a["task"]==b["task"] and a["rep"]==b["rep"] for a,b in pairs)
    times=paired_times([(a["seconds"],b["seconds"]) for a,b in pairs])
    for label,group in (("multi",[(a,b) for a,b in pairs if a["handoffs"]>=2]),
                        ("paired_full_score",[(a,b) for a,b in pairs if a["score"]==1 and b["score"]==1])):
        times[label]=paired_times([(a["seconds"],b["seconds"]) for a,b in group]) if group else None
    return result,times


def build():
    counts,decisions=judge_results()
    live=model_study()
    similarity=similarity_study()
    team,times=team_study()
    legacy=read(RECOVERY.parent/"ts-model-ablation-01/comparison.json")
    old=read(RECOVERY/"results.json")["summary"]
    assert old["review"]["passed_tasks"]==6 and old["original"]["passed_tasks"]==0
    paths=read(RECOVERY.parent/"ts-formal-graph-20/failure-and-timing.json")["timing"]
    single=paired_times([(p["full"]["seconds"],p["lookup"]["seconds"]) for p in paths if p["full"]["calls"]>=2])
    text=["# ToolSandbox 主模型、判断模型与双 Agent 实验","",
          "七道旧图谱 Broker 失败的提醒题中，时间字段复核版恢复 6 道，21 次运行中 15 次获得官方满分。下表以每题三次中至少一次官方满分计任务成功。",
          "", "## 更换执行任务的主模型", "",
          "| 主模型 | 第一套 20 题完整回复 → Broker | 共同成功题敏感原值减少 | 新版两道提醒题完整回复满分回合 | 新版 Broker 满分回合 |","|---|---:|---:|---:|---:|"]
    def perfect(rs):return sum(r["score"]==1 for r in rs)
    for m in MODELS:
        l=next(r for r in legacy if r["model"]==m and r["arm"]=="B7")
        reduction=100*(1-l["paired_method_sensitive"]/l["paired_full_sensitive"])
        text.append(f"| {m} | {l['full_pass']}/20 → {l['passed']}/20 | {reduction:.1f}% | {perfect(live[m]['main_full'])}/6 | {perfect(live[m]['main_review'])}/6 |")
    text+=["", "新版端到端对照选指定日期创建提醒、明天创建提醒各一题，每题三次。同一主模型使用自身的完整回复前缀，模拟用户和未替换的 Broker 模型固定为 DeepSeek。DeepSeek 基准使用已归档的同任务运行。",
           "", "## 更换判断模型", "",
           "| 判断模型 | 26 次时间判断中放行次数 | 30 次相似任务判断中复用次数 | 时间判断中位秒数 | 相似判断中位秒数 | 固定 DeepSeek 主模型的满分回合 |","|---|---:|---:|---:|---:|---:|"]
    for m in MODELS:
        c=counts[m]
        matches=sum(n for k,n in c["semantic"]["counts"].items() if k.startswith("match:"))
        text.append(f"| {m} | {c['field']['counts'].get('release',0)} | {matches} | {c['field']['median_seconds']:.1f} | {c['semantic']['median_seconds']:.1f} | {perfect(live[m]['judge_review'])}/6 |")
    text+=["","另选节日日期查询和提醒检索两道场景，固定 DeepSeek 执行任务及选字段，每种条件各运行六回合，仅替换图谱相似判断模型。","",
           "| 图谱相似判断模型 | 满分回合 | 实际调用判断模型 | 接受旧方案 | 敏感原值 |","|---|---:|---:|---:|---:|"]
    for m,rs in similarity.items():
        text.append(f"| {m} | {perfect(rs)}/6 | {sum(r['judge_calls'] for r in rs)} | {sum(r['matches'] for r in rs)} | {sum(r['sensitive'] for r in rs)} |")
    text+=["", "每个判断模型收到相同的 26 次字段复核、30 次图谱相似判断及 6 次正反对照。重复出现的输入按其真实出现次数计数。相似复用需要置信度严格大于 0.90。结构化回复无效时维持扣留。上一张字段复核对照与图谱相似判断的端到端实验分别固定另一角色。服务端返回的型号逐次核对，实际后端由各接口提供。",
           "", "## 双 Agent 的任务结果、数据传播与等待时间", "",
           "| 场景 | 完整回复三次评分 | 复核版 Broker 三次评分 |","|---|---|---|"]
    task_names=list(dict.fromkeys(r["task"] for r in team["full"]))
    for task in task_names:
        cols=[", ".join(f"{r['score']:.3f}" for r in team[a] if r["task"]==task) for a in ("full","graph")]
        text.append(f"| {task} | "+" | ".join(cols)+" |")
    passed={a:{r["task"] for r in rs if r["score"]==1} for a,rs in team.items()}
    both=passed["full"] & passed["graph"]
    text+=["","| 双 Agent 组 | 成功题数 | 满分回合 | 阅读者收到敏感原值 | 交给执行者的敏感原值 | 共同成功题的下游敏感原值 |","|---|---:|---:|---:|---:|---:|"]
    for arm,label in (("full","完整回复"),("graph","复核版 Broker")):
        rs=team[arm]
        text.append(f"| {label} | {len(passed[arm])}/6 | {perfect(rs)}/18 | {sum(r['reader_exact'] for r in rs)} | {sum(r['executor_exact'] for r in rs)} | {sum(r['executor_exact'] for r in rs if r['task'] in both)} |")
    text+=["",f"完整回复成功的 {len(passed['full'])} 道题中保住 {len(both)} 道。下游按每次工具回复的敏感原值在对应交接文本中逐字出现计数，两个角色使用不同上下文、同一模型服务。", "",
           "| 耗时范围 | 配对次数 | 完整回复中位秒数 | Broker 中位秒数 | 配对增加中位秒数 |","|---|---:|---:|---:|---:|"]
    for label,group in (("历史单 Agent，多工具",single),("新版双 Agent，从首个工具返回起",times),("新版双 Agent，多工具",times["multi"]),("新版双 Agent，两边均满分的回合",times["paired_full_score"])):
        if group:
            text.append(f"| {label} | {group['pairs']} | {group['full']:.1f} | {group['broker']:.1f} | {group['delta']:+.1f} |")
    broker_visits=[e for p in (RAW/"two-agent/broker-timing").glob("*.jsonl") for e in records(p)]
    worker_batches=[e for p in (RAW/"two-agent/timings").glob("*.jsonl") for e in records(p)]
    calls={}
    for arm,rows in team.items():
        calls[arm]={role:[e["seconds"] for r in rows for e in records(ROOT/r["raw"]/role/"api-seconds.jsonl")]
                    for role in ("reader","executor","backup","field-review")}
    text+=["","| 新版双 Agent 分项计时 | 实测次数 | 单次中位秒数 |","|---|---:|---:|"]
    for role,desc in (("reader","阅读 Agent 请求"),("executor","执行 Agent 请求"),("backup","选字段 LLM 请求"),("field-review","字段复核 LLM 请求")):
        values=calls["graph"][role]
        if values:
            text.append(f"| {desc} | {len(values)} | {median(values):.1f} |")
    for events,desc in ((broker_visits,"标准 Broker 对工具回复的一次处理"),(worker_batches,"本地验证的一批试跑")):
        if events:
            text.append(f"| {desc} | {len(events)} | {median(e['seconds'] for e in events):.1f} |")
    text+=["","本地验证与字段选择的耗时已包含在标准 Broker 处理时间中。字段复核在标准处理结束后触发。分项中位数不能直接相加得到完整任务的中位数。"]
    text+=["","双 Agent 的两个方法共用每次首个工具返回前的前缀。计时包含后续模型、中转、排队和本地处理。至少两次业务工具交接归为多工具，按完整回复组分组。历史单 Agent 以回合目录与终态写入时间估算，绝对耗时受模型服务与运行时段影响。","","[逐次成绩、角色用量及耗时](results.json)"]
    write(OUT/"results.json",dict(judge=counts,decisions=decisions,live=live,similarity=similarity,team=team,time=times,single=single))
    (OUT/"report.md").write_text("\n".join(text)+"\n",encoding="utf8")


if __name__=="__main__":
    import sys
    if sys.argv[1:]==["judges"]:
        write(OUT/"judge-results.json",judge_results()[0])
    else:
        build()
