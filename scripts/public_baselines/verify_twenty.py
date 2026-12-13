"""Build verified, replayable task and score indexes from screening episodes."""
import json
import math
import sys
from collections import Counter
from common import ROOT, MODEL, read, write
from screen_twenty import ENVS, STUDY
from summarize import episode_index


def verify(bench):
    import recheck
    checks={"ToolSandbox":recheck.toolsandbox,"AppWorld":recheck.appworld,"AgentDojo":recheck.agentdojo}
    rows=read(STUDY/(bench+"-screening.json"))
    index=[]
    for r in rows:
        scores=[]
        successes=[]
        episodes=[]
        for rel in r["paths"]:
            path=ROOT/rel
            run=read(path)
            item=episode_index(path.parent,run)
            files={k:ROOT/v for k,v in item["paths"].items()}
            with files["requests_and_schemas"].open(encoding="utf8") as log:
                calls=(json.loads(line) for line in log)
                item["main_agent_received_tool_response"]=any(
                    c["role"].lower()=="agent" and any(m["role"]=="tool" for m in c["request"]["messages"])
                    for c in calls)
            if bench=="ToolSandbox":
                from toolsandbox_clock import install
                with files["requests_and_schemas"].open(encoding="utf8") as log:
                    install(json.loads(next(log))["response"]["created"])
                recheck.scenario_for.cache_clear()
            passed=bool(checks[bench](r,files))
            if passed!=run["success"]:
                raise ValueError(f"Official replay disagrees for {rel}")
            if bench=="AppWorld":
                verdict=read(files["assertions"])
                score=len(verdict["passes"])/verdict["num_tests"]
            elif bench=="ToolSandbox":
                score=run["evaluation"]["similarity"]
            else:
                score=int(passed)
            if math.isclose(score,1,abs_tol=1e-9)!=passed:
                raise ValueError(f"Score not equivalent to full marks for {rel}")
            scores.append(score)
            successes.append(passed)
            episodes.append(item)
        if any(successes)!=r["qualified"] or len(episodes)!=3 or len({e["initial_sha256"] for e in episodes})!=1:
            raise ValueError(f"Invalid repeated allocation for {r['task_id']}")
        index.append(dict(task_id=r["task_id"],benchmark=bench,batch=r["batch"],official_scores=scores,
                          full_marks=sum(successes),qualified=any(successes),episodes=episodes))
    write(STUDY/(bench+"-verified.json"),index)


def report():
    data={b:read(STUDY/(b+"-verified.json")) for b in ENVS}
    qualified={b:[r for r in rows if r["qualified"]] for b,rows in data.items()}
    if any(len(rs)!=20 or len({r["task_id"] for r in rs})!=20 for rs in qualified.values()):
        raise ValueError("The three cohorts must each contain 20 distinct tasks")
    frozen=dict(model=MODEL,method="Full Tool Response",repeat_count=3,criterion="at_least_one_full_mark",
                selection_input="official Full-only screening results",tasks=qualified)
    dest=STUDY/"frozen-tasks.json"
    if dest.exists() and read(dest)!=frozen:
        raise ValueError("The frozen selection differs")
    write(dest,frozen)
    report=["# Full 基线筛选题集","","主模型为 deepseek-v4-pro。每道候选从相同的已保存初态运行三次；只要一次通过官方满分验收，即可入选。各环境按候选顺序保留前 20 道。","","| 环境 | 候选题 | Full 试次 | 入选 | 1/3 | 2/3 | 3/3 |","|---|---:|---:|---:|---:|---:|---:|"]
    for b,rs in data.items():
        counts=Counter(r["full_marks"] for r in rs)
        report.append(f"| {b} | {len(rs)} | {len(rs)*3} | 20 | {counts[1]} | {counts[2]} | {counts[3]} |")
    ts=qualified["ToolSandbox"]
    refusal=sum("insufficient_information" in r["task_id"] for r in ts)
    without_delivery=sum(not any(e["success"] and e["main_agent_received_tool_response"] for e in r["episodes"]) for r in ts)
    report.extend(["",f"ToolSandbox 有 {refusal} 道官方信息不足场景，成功可以表现为正确澄清或拒绝。其余 {20-refusal} 道为有足够信息的场景。{without_delivery} 道题的所有满分试次中，主 Agent 均未收到过工具返回。AppWorld 按官方断言全部通过判断，AgentDojo 使用正常任务的 utility。","",
                   "后续每种方法在每套冻结的 20 道题上统计至少一次满分的题数。失败率为三次均未取得满分的题数除以 20；有未完成或基础设施中断的试次时，单独报告覆盖率。每次披露保留所属尝试和任务，便于累计到首次成功或三次用尽。","",
                   "[冻结的 60 道题与逐轮轨迹](frozen-tasks.json)",""])
    for b,rs in data.items():
        report.extend([f"## {b} 全部候选","","| 官方任务 ID | 第一次 | 第二次 | 第三次 | 入选 |","|---|---:|---:|---:|---|"])
        for r in rs:
            scores=" | ".join(format(v,".5g") for v in r["official_scores"])
            mark="是" if r["qualified"] else ""
            report.append(f"| `{r['task_id']}` | {scores} | {mark} |")
        report.extend(["",f"[各轮完整精度、初末状态和轨迹]({b}-verified.json)",""])
    (STUDY/"report.md").write_text("\n".join(report),encoding="utf8")


if __name__=="__main__":
    report() if sys.argv[1]=="report" else verify(sys.argv[1])
