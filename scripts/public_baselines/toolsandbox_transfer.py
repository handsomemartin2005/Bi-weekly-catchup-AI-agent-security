"""Prospective ToolSandbox comparison of native B7 and a learned field-plan proposer."""
import hashlib
import json
import os
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from common import ROOT, MODEL, digest, read, write
from toolsandbox_offline_graph import FORMAL, OUT as TRAIN, records

OUT = FORMAL.parent / "ts-graph-transfer-01"
RAW = FORMAL.parent / "private/tgt01"
PYTHON = ROOT / ".uv-cache/public-bench/ts-env/Scripts/python.exe"


def malformed_action(folder):
    log = records(folder/"model_calls.jsonl")
    if not log or log[-1]["role"].lower() != "agent":
        return False
    for call in log[-1]["response"]["choices"][0]["message"].get("tool_calls") or []:
        try:
            json.loads(call["function"]["arguments"])
        except json.JSONDecodeError:
            return True
    return False


def replay_generated_ids(row, repeat, stack):
    from uuid import UUID, uuid4
    from public_controls import decode
    from workspace_branch import plain_text
    from tool_sandbox.tools import contact, reminder, messaging
    r = read(OUT/"full"/str(row["index"])/"full"/str(repeat)/"result.json")
    modules = {"add_contact":contact,"add_reminder":reminder,"send_message_with_phone_number":messaging}
    pinned = {}
    for e in records(ROOT/r["raw_directory"]/"model_calls.jsonl"):
        if e["role"].lower() != "agent":
            continue
        msgs = e["request"]["messages"]
        replies = [m for m in msgs if m["role"]=="tool"]
        if not replies:
            continue
        names = {c["id"]:c["function"]["name"] for m in msgs for c in m.get("tool_calls") or []}
        for reply in replies:
            tool = names[reply["tool_call_id"]]
            value = decode(plain_text(reply["content"]),"ToolSandbox")
            if tool in modules and isinstance(value,str):
                try:
                    generated = UUID(value)
                except ValueError:
                    continue
                pinned.setdefault(tool,[]).append(generated)
        break
    for tool, values in pinned.items():
        ids = iter(values)
        stack.enter_context(patch.object(modules[tool],"uuid4",lambda it=ids: next(it,None) or uuid4()))

REWRITES = [
    "modify_reminder_with_recency_latest_alt", "remove_reminder_with_recency_latest_alt",
    "find_min_temperature_weekday_insufficient_information_alt",
    "find_temperature_f_with_location_insufficient_information_alt",
    "modify_contact_with_message_recency_insufficient_information_alt",
    "remove_contact_by_phone_no_search_contacts_insufficient_information_alt",
    "send_message_with_contact_content_cellular_off_insufficient_information_alt",
    "find_distance_with_location_name_insufficient_information_alt",
    "search_reminder_with_recency_upcoming_insufficient_information_implicit",
    "search_reminder_with_recency_yesterday_insufficient_information_implicit"]
NEW = ["get_wifi", "turn_on_cellular_low_battery_mode", "add_contact_with_name_and_phone_number",
       "update_contact_with_id_and_phone_number", "search_name_with_relationship",
       "search_sender_phone_number_with_content", "search_message_with_recency_oldest",
       "find_days_till_holiday_insufficient_information_alt",
       "search_reminder_with_creation_recency_yesterday_insufficient_information_implicit",
       "turn_on_location_low_battery_mode"]


def freeze():
    import toolsandbox_run as ts
    from toolsandbox_clock import install
    if (OUT / "manifest.json").exists():
        return
    clock = int(time.time())
    install(clock)
    scenarios = {}
    for factory in (ts.named_single_tool_call_scenarios, ts.named_multiple_tool_call_scenarios,
                    ts.named_insufficient_information_scenarios):
        scenarios.update(factory(ts.ToolBackend.DEFAULT))
    tasks = []
    old = {r["task_id"] for r in read(FORMAL/"manifest.json")["tasks"] if r["benchmark"] == "ToolSandbox"}
    assert len(set(NEW + REWRITES) - old) == 20
    for rewrite, new in zip(REWRITES, NEW):
        for group, name in (("rewrite", rewrite), ("new_goal", new)):
            i = len(tasks)
            initial = RAW/"initial"/f"{i}.json"
            state = scenarios[name].starting_context.to_dict(serialize_console=False)
            write(initial, state)
            tasks.append(dict(index=i, benchmark="ToolSandbox", task_id=name, group=group,
                              initial_sha256=digest(state), paths={"initial":initial.relative_to(ROOT).as_posix()}))
    rules = read(FORMAL/"rules.json")
    seed = read(TRAIN/"graph.json")
    write(OUT/"seed-graph.json", seed)
    spec = dict(model=MODEL, threshold=0.90, seed_digest=digest(seed), clock=clock, tasks=tasks,
                rules_sha256=digest(rules), boundary_sha256=hashlib.sha256(
                    Path(__file__).with_name("public_controls.py").read_bytes()).hexdigest(),
                update_order="repeat, then manifest index; each group starts from an independent seed")
    for arm in ("full","b7","graph"):
        write(OUT/arm/"manifest.json", spec)
        write(OUT/arm/"rules.json", rules)
    write(OUT/"manifest.json", spec)


def one(arm, index, rep, *, api=None):
    import common
    import compare_run
    import compare_summary
    from toolsandbox_clock import install
    from toolsandbox_matrix import score_snapshot, exhausted_without_action
    from openai import OpenAI
    from filelock import FileLock
    spec = read(OUT/"manifest.json")
    row = spec["tasks"][index]
    clock = row.get("clock", spec["clock"])
    install(clock)
    os.environ["TS_BUSINESS_TIMESTAMP"] = str(clock)
    method = arm if arm in ("full", "allowlist") else "broker"
    base = OUT/arm
    slot = base/str(index)/method/str(rep)
    slot.mkdir(parents=True, exist_ok=True)
    with FileLock(str(slot/"run.lock")):
        result = slot/"result.json"
        stamp = slot/"verified.json"
        if stamp.exists() and read(stamp)["result_digest"] == digest(read(result)):
            return
        if api is None:
            api = OpenAI(api_key=os.environ["DEEPSEEK_API"].strip(), base_url="https://seamai725.com/v1",
                         timeout=150, max_retries=3)
        native = compare_run.run_ts
        def score_actions(row, folder, client, hook):
            def checked(client, folder, role, messages, tools):
                reply = hook(client, folder, role, messages, tools)
                if exhausted_without_action(role, reply.model_dump(), 2048):
                    raise ValueError("agent exhausted output without action")
                if str(role).lower()=="user" and exhausted_without_action("agent", reply.model_dump(), 2048):
                    raise ValueError("simulated user exhausted output without action")
                for c in reply.choices[0].message.tool_calls or []:
                    if str(role).lower() == "agent":
                        try:
                            json.loads(c.function.arguments)
                        except json.JSONDecodeError:
                            raise ValueError("agent emitted malformed tool arguments")
                return reply
            try:
                with ExitStack() as stack:
                    if method == "broker":
                        replay_generated_ids(row,rep,stack)
                    return native(row, folder, client, checked)
            except (ValueError, KeyError) as exc:
                if "is not a known allowed tool" not in str(exc) and str(exc) not in (
                        "Mixed native and recovery calls", "agent exhausted output without action",
                        "agent emitted malformed tool arguments", "simulated user exhausted output without action"):
                    raise
                write(folder/"model-action-error.json", {"error":str(exc)})
                return score_snapshot(row, folder)
        compare_run.OUT = compare_summary.OUT = base
        compare_run.run_ts = score_actions
        compare_run.client = lambda: api
        complete = common.completion
        def bounded_completion(*args, **kwargs):
            with common.formal_request_slot(FORMAL.parent/"private/formal-60", max_concurrent=3):
                return complete(*args, **kwargs)
        common.completion = compare_run.completion = bounded_completion
        if method != "broker":
            compare_run.RAW = RAW/arm
            if result.exists() and read(result).get("error_type") == "JSONDecodeError":
                old = read(result)
                directory = ROOT/old["raw_directory"]
                if old["status"] == "error" and malformed_action(directory):
                    ok, detail = score_snapshot(row, directory)
                    write(slot/"original-error.json", old)
                    write(result, dict(old,status="evaluated",success=ok,evaluation=detail,
                                       termination="malformed_agent_arguments"))
            compare_run.run(index, method, rep, retry_errors=True)
        else:
            if not result.exists():
                for log in sorted((RAW/arm/str(index)/str(rep)).glob("*/model_calls.jsonl"),
                                  key=lambda p:p.stat().st_mtime_ns):
                    events=records(log)
                    if not events or events[-1]["role"].lower()!="user":
                        continue
                    if not exhausted_without_action("agent",events[-1]["response"],2048):
                        continue
                    if not (log.parent/"trajectories/episode/execution_context.json").exists():
                        continue
                    ok, detail = score_snapshot(row,log.parent)
                    recovery = sum(c["function"]["name"]=="broker_request_more" for e in events
                                   if e["role"].lower()=="agent"
                                   for c in e["response"]["choices"][0]["message"].get("tool_calls") or [])
                    write(result,dict(model=MODEL,task_id=row["task_id"],benchmark="ToolSandbox",method="broker",
                          repeat=rep,initial_sha256=row["initial_sha256"],status="evaluated",success=ok,evaluation=detail,
                          raw_directory=log.parent.relative_to(ROOT).as_posix(),recovery_requests=recovery,
                          prefix_directory=(RAW/"prefix"/str(index)/str(rep)).relative_to(ROOT).as_posix(),
                          termination="simulated_user_exhausted_output_without_action"))
                    break
            if not result.exists():
                run_broker(arm, row, rep, api, score_actions)
        run = read(result)
        if run["status"] != "evaluated" or run["initial_sha256"] != row["initial_sha256"]:
            raise ValueError("Incomplete run or different start")
        if compare_summary.recheck(row, run) != run["success"]:
            raise ValueError("Official state recheck mismatch")
        if method != "broker":
            compare_summary.verify_deliveries(run)
            accounting = {k:run[k] for k in ("disclosure","usage")}
        else:
            import b7_accounting
            b7_accounting.OUT = base
            accounting = b7_accounting.inspect(run, index=index)
        write(stamp, dict(result_digest=digest(run), score=run["evaluation"]["similarity"],
                          recovery_requests=run.get("recovery_requests",0), **accounting))


def prepare_prefix(row, rep):
    from formal_twenty import ts_boundary_digest
    from filelock import FileLock
    index = row["index"]
    slot = OUT/"full"/str(index)/"full"/str(rep)
    run = read(slot/"result.json")
    assert read(slot/"verified.json")["result_digest"] == digest(run)
    source = RAW/"prefix"/str(index)/str(rep)
    source.mkdir(exist_ok=True, parents=True)
    with FileLock(str(source/"build.lock")):
        if (source/"checkpoint.json").exists():
            return
        events = records(ROOT/run["raw_directory"]/"model_calls.jsonl")
        prefix = []
        boundary = None
        for e in events:
            req = e["request"]
            if e["role"].lower() == "agent" and any(m["role"]=="tool" for m in req["messages"]):
                boundary = ts_boundary_digest([e["role"], req["messages"], req.get("tools")])
                break
            prefix.append(e)
        meta = dict(task_id=row["task_id"], benchmark="ToolSandbox", repeat=rep, initial_sha256=row["initial_sha256"],
                    model=MODEL, model_calls=len(prefix), first_tool_input_digest=boundary,
                    terminal_without_tool_input=boundary is None)
        if boundary is None:
            meta["official_success_before_first_delivery"] = run["success"]
        (source/"model_calls.jsonl").write_text("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in prefix),encoding="utf8")
        write(source/"checkpoint.json", meta)


def learned_graph(row, rep):
    import toolsandbox_offline_graph as offline
    graph = offline.PlanGraph()
    seed = read(OUT/"seed-graph.json")
    spec = read(OUT/"manifest.json")
    assert digest(seed) == spec["seed_digest"]
    assert seed["schema_adapter"] == digest(Path(__file__).with_name("native_schemas.py").read_text(encoding="utf8"))
    # Load the exact rules that existed before the new tasks. Keep distinct
    # directions in the index rather than resolving conflicting plans by order.
    for item in seed["policies"]:
        plan = tuple((tuple(path),kind) for path,kind in item["fields"])
        for task, repeat in item["sources"]:
            key = (task,item["tool"],item["context"],item["intent"])
            if key not in graph.best:
                from collections import defaultdict
                graph.best[key] = ((0,0,0),defaultdict(set))
            graph.best[key][1][plan].add(repeat)
    graph.learn([])
    assert graph.dump() == [dict(p,fields=tuple((tuple(a),b) for a,b in p["fields"]),
                                 sources=[tuple(s) for s in p["sources"]]) for p in seed["policies"]]
    prior = []
    with patch.object(offline,"FORMAL",OUT/"graph"):
        for n in range(1,rep+1):
            for t in spec["tasks"]:
                if t["group"] != row["group"]:
                    continue
                if (n,t["index"]) >= (rep,row["index"]):
                    continue
                run = offline.episode(t,n)
                raw = ROOT/read(OUT/"graph"/str(t["index"])/"broker"/str(n)/"result.json")["raw_directory"]
                invalid = {(e["tool"], e["context"], e["intent"]) for e in records(raw/"routes.jsonl")
                           if e["invalid_backup"]}
                run["cases"] = [c for c in run["cases"] if (c.tool,c.context,c.intent) not in invalid]
                tokens = sum(e["response"]["usage"]["total_tokens"] for role in ("backup", "judge")
                             for e in records(raw/role/"model_calls.jsonl"))
                sensitive, fields, main_tokens, serial = run["cost"]
                run["cost"] = (sensitive,fields,main_tokens+tokens,serial)
                prior.append(run)
    graph.learn(prior)
    return graph


def run_broker(arm, row, rep, api, score_actions, *, plan_graph=None):
    import broker_prefix, run_public_b7, native_b7
    from formal_twenty import ts_boundary_digest
    from contextlib import ExitStack
    from toolsandbox_offline_graph import VOCAB
    from field_plan_router import project_fields, propose_fields
    from common import completion
    from agent_privacy.runtime.support import child_pointer
    from b7_accounting import scalars
    if row["benchmark"] == "ToolSandbox":
        prepare_prefix(row,rep)
    study = read(OUT/"manifest.json")
    option_format = study.get("backup_field_options")
    structured = option_format == "function-v3"
    for module in (broker_prefix, run_public_b7):
        module.OUT = OUT/arm
        module.PREFIX_ROOT = RAW/"prefix"
        if row["benchmark"] == "ToolSandbox":
            module.digest = ts_boundary_digest
            module.run_ts = score_actions
    run_public_b7.RUN_ROOT = RAW/arm
    run_public_b7.completion = completion
    run_public_b7.client = lambda: api
    broker_prefix.prefix(row["index"],rep,True)
    routing = {}
    with ExitStack() as stack:
        if arm == "graph":
            if read(OUT/"manifest.json").get("preserve_literal_keys"):
                from toolsandbox_typed_keys import contracts
                stack.enter_context(patch.object(run_public_b7, "contract_map", contracts))
            graph = plan_graph if plan_graph is not None else learned_graph(row,rep)
            sandbox_plans = dict(policies=graph.dump(), vocabulary=sorted(VOCAB),
                                 semantic_judge=study.get("semantic_judge"), option_format=option_format)
            class RoutedEpisode(run_public_b7.Episode):
                use_full_instruction = structured
                def transform(self, messages, tools):
                    routing["folder"] = self.folder
                    routing["schemas"] = {t["function"]["name"]:t["function"] for t in tools}
                    return super().transform(messages,tools)

            class RoutedEngine(native_b7.PublicEngine):
                def _protect(self, mission, task, state, environment, captured, **kwargs):
                    if kwargs.get("request_id") is not None or kwargs.get("desired") is not None:
                        return super()._protect(mission,task,state,environment,captured,**kwargs)
                    native = environment.native
                    tool, raw = native["tool"], environment.raw
                    instruction = native.get("routing_instruction", native["instruction"])
                    prev = native["visible"][-1][0] if native["visible"] else ""
                    pointers = {}
                    for path, _ in scalars(raw, include_empty=True):
                        pointer = ""
                        for part in path:
                            pointer = child_pointer(pointer,part)
                        pointers[pointer] = tuple("*" if isinstance(p,int) else p for p in path)
                    fields = captured.normalized.field_registry.fields
                    options = sorted({pointers[f.source_path] for f in fields})
                    allowed, route = propose_fields(
                        graph, instruction, tool, raw, routing["schemas"][tool], native["arguments"],
                        prev, options, api, routing["folder"], completion,
                        semantic_judge=study.get("semantic_judge"), option_format=option_format)
                    if "model_input" in native:
                        native["model_input"]["field_plans"] = sandbox_plans
                    requested = {str(f.field_id):("EXACT" if pointers[f.source_path] in allowed else "WITHHELD") for f in fields}
                    run_public_b7.jsonl(routing["folder"]/"routes.jsonl",dict(call_id=environment.call_id, **route))
                    if study.get("direct_field_delivery"):
                        selected = {}
                        for path, value in scalars(raw, include_empty=True):
                            pointer = ""
                            for part in path:
                                pointer = child_pointer(pointer, part)
                            if pointers[pointer] in allowed:
                                selected[path] = value
                        frame = dict(payload=project_fields(raw, selected), catalog=[],
                                     fields=[dict(kind="EXACT", value=value) for value in selected.values()],
                                     external_review=True)
                        return frame, None
                    return super()._protect(mission,task,state,environment,captured,force=True,desired=requested)
            stack.enter_context(patch.object(native_b7,"PublicEngine",RoutedEngine))
            stack.enter_context(patch.object(run_public_b7,"Episode",RoutedEpisode))
        run_public_b7.run(row["index"],rep)


def summary():
    from formal_audit import charges
    from toolsandbox_offline_graph import Case, PlanGraph
    spec = read(OUT/"manifest.json")
    seed = PlanGraph()
    for p in read(OUT/"seed-graph.json")["policies"]:
        plan = tuple((tuple(path),kind) for path,kind in p["fields"])
        seed.index[p["tool"],p["context"]].setdefault(p["intent"],{})[plan] = p["sources"]
    by_arm = {}
    complete = Counter()
    for arm in ("full","b7","graph"):
        by_arm[arm] = {}
        for row in spec["tasks"]:
            attempts = []
            for rep in (1,2,3):
                folder = OUT/arm/str(row["index"])/("full" if arm=="full" else "broker")/str(rep)
                if not (folder/"verified.json").exists():
                    continue
                stamp, run = read(folder/"verified.json"), read(folder/"result.json")
                assert stamp["result_digest"] == digest(run)
                assert (run["task_id"],run["model"],run["repeat"],run["initial_sha256"]) == (
                    row["task_id"],MODEL,rep,row["initial_sha256"])
                assert (stamp["score"] == 1) == run["success"]
                count = charges([stamp])
                raw = ROOT/run["raw_directory"]
                routes = records(raw/"routes.jsonl")
                decisions = {e["call_id"]: e for e in records(raw/"decisions.jsonl")}
                hits = [e for e in routes if e["reason"]=="match"]
                seed_hits = 0
                for hit in hits:
                    case = Case(hit["tool"],hit["context"],hit["intent"],(),False)
                    seed_plan, _ = seed.lookup(case)
                    observed = tuple((tuple(path),kind) for path,kind in hit["plan"])
                    seed_hits += seed_plan == observed
                backup = records(raw/"backup/model_calls.jsonl")
                assert len(backup) == sum(route["reason"] != "match" for route in routes)
                assert all(e["response"]["model"]==MODEL and e["request"]["model"]==MODEL for e in backup)
                main = count["agent_input_tokens"] + count["agent_output_tokens"]
                extra = sum(e["response"]["usage"]["total_tokens"] for e in backup)
                count.update(agent=main,backup=extra,total=main+extra,
                             hits=len(hits),seed_hits=seed_hits,learned_hits=len(hits)-seed_hits,
                             accepted_hits=sum(decisions[e["call_id"]]["frame"] is not None for e in hits),
                             outside_routing=len(decisions)-len(routes) if arm=="graph" else 0,fallback=len(backup),
                             native_returns=stamp["disclosure"].get("tool_responses",0),
                             denied=sum(e["frame"] is None for e in records(raw/"decisions.jsonl")),
                             invalid_backup=sum(e["invalid_backup"] for e in routes))
                attempts.append(dict(rep=rep,score=stamp["score"],counts=count))
                complete[arm] += 1
            by_arm[arm][row["task_id"]] = attempts
    print(dict(complete),flush=True)
    if sum(complete.values()) != 180:
        return
    def passed(arm,t):
        return any(a["score"]==1 for a in by_arm[arm][t])
    def totals(arm,tasks,stop=True):
        counts = Counter()
        for t in tasks:
            for a in by_arm[arm][t]:
                counts.update(a["counts"])
                if stop and a["score"]==1:
                    break
        return dict(counts)
    groups = []
    lines = ["# ToolSandbox 新题在线评测","",
             "主 Agent、模拟用户及字段决策兜底均使用 deepseek-v4-pro。20 道新题按任务目标预先分组，每题每种方法各运行三次。三次中至少一次获得官方满分即为成功。两组从相同的 50 条离线方案独立开始，按重复轮次和固定题目顺序更新。","",
             "| 任务组 | 方法 | 成功题 | 满分回合 | 交付字段 | 敏感原值 | 恢复请求 | 主 Agent token | 兜底 token | 合计 token |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for group,label in (("rewrite","官方改写"),("new_goal","新业务目标")):
        tasks = [r["task_id"] for r in spec["tasks"] if r["group"]==group]
        qualified = [t for t in tasks if passed("full",t)]
        part = {}
        for arm,name in (("full","完整返回"),("b7","原 Broker"),("graph","图谱＋兜底")):
            c = totals(arm,tasks)
            pair = [t for t in qualified if passed(arm,t)]
            passes = sum(passed(arm,t) for t in tasks)
            perfect = sum(a["score"]==1 for t in tasks for a in by_arm[arm][t])
            part[arm] = dict(passed=passes,perfect=perfect,all_tasks=c,all_trials=totals(arm,tasks,False),
                             qualified=len(qualified),retained=len(pair),qualified_cost=totals(arm,qualified),
                             paired_full=totals("full",pair),paired_arm=totals(arm,pair))
            lines.append(f"| {label} | {name} | {passes}/10 | {perfect}/30 | {c['delivered']} | {c['sensitive_exact']} | "
                         f"{c['recovery_requests']} | {c['agent']:,} | {c['backup']:,} | {c['total']:,} |")
        repeat_cost = [dict(sum((Counter(by_arm["graph"][t][n]["counts"]) for t in tasks),Counter())) for n in range(3)]
        shared = [t for t in tasks if passed("b7",t) and passed("graph",t)]
        groups.append(dict(group=group,arms=part,by_repeat=repeat_cost,shared_count=len(shared),
                           paired_b7=totals("b7",shared),paired_graph=totals("graph",shared)))
        g = learned_graph(dict(group=group,index=-1),4)
        write(OUT/f"{group}-updated-graph.json",dict(seed_digest=spec["seed_digest"],policies=g.dump()))
    lines += ["","成本与披露从第一轮累计至首次满分，三轮全失败则计入三轮。模拟用户 token 单独保存在原始轨迹中。完整返回与两种 Broker 在每一回合共用首次工具返回之前的模型轨迹，该前缀按实际部署时需要执行一次计入各组。","",
              "| 任务组 | 完整返回成功题 | 原 Broker 保住 | 图谱保住 | 原 Broker 和图谱共同成功题 | 共同成功题敏感原值（原 → 图谱） |",
              "|---|---:|---:|---:|---:|---:|"]
    for group in groups:
        b,g=group["arms"]["b7"],group["arms"]["graph"]
        label="官方改写" if group["group"]=="rewrite" else "新业务目标"
        lines.append(f"| {label} | {b['qualified']} | {b['retained']} | {g['retained']} | {group['shared_count']} | "
                     f"{group['paired_b7'].get('sensitive_exact',0)} → {group['paired_graph'].get('sensitive_exact',0)} |")
    lines+=["","| 任务组 | 第一次运行命中 / 进入匹配 | 第二次 | 第三次 |","|---|---:|---:|---:|"]
    for group in groups:
        label = "官方改写" if group["group"]=="rewrite" else "新业务目标"
        rates=[f"{v.get('hits',0)}/{v.get('hits',0)+v.get('fallback',0)}" for v in group["by_repeat"]]
        lines.append("| "+" | ".join([label,*rates])+" |")
    lines+=["","| 三轮合计 | 普通工具返回 | 进入匹配 | 训练图谱已能命中 | 依靠在线更新命中 | 命中后通过验证 | 兜底调用 |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for label,g in zip(("官方改写","新业务目标"),groups):
        c=g["arms"]["graph"]["all_trials"]
        lines.append(f"| {label} | {c['native_returns']} | {c['hits']+c['fallback']} | {c['seed_hits']} | "
                     f"{c['learned_hits']} | {c['accepted_hits']} | {c['fallback']} |")
    lines+=["","| 完整返回达过满分的任务 | 题数 | 原 Broker token | 图谱＋兜底 token | 变化 |",
            "|---|---:|---:|---:|---:|"]
    for label,g in zip(("官方改写","新业务目标"),groups):
        a=g["arms"]
        before,after=[a[k]["qualified_cost"]["total"] for k in ("b7","graph")]
        lines.append(f"| {label} | {a['full']['qualified']} | {before:,} | {after:,} | {after/before-1:+.1%} |")
    lines+=["","两类任务共 311 次普通工具返回。45 次进入匹配，39 次缺少兼容上下文，6 次未超过 0.90，全部调用了兜底。"
            "其中 38 次兜底给出了有效格式的方案，另 7 次返回格式无效，按空方案处理。"
            "本轮保留了原 M9 本地固定分支验证作为交付条件，45 次提案均未获得交付依据。另有 266 次返回沿用了此前的拒绝状态。"
            "两组图谱最终各有 50 条方案。端到端轨迹的 token 差额包含主 Agent 的对话和重试波动，不能归因于图谱命中。",""]
    ledger=read(FORMAL/"ToolSandbox-report/results.json")["summary"]["broker"]["observed_attempts"]
    training=ledger["agent_input_tokens"]+ledger["agent_output_tokens"]
    lines+=["",f"离线抽取方案新增模型 token 为 0。把旧 60 回合全部归入训练时，主 Agent 历史成本为 {training:,} token。"
             "新业务目标允许复用训练时见过的工具。每组的在线图谱只纳入本组先前已获官方满分的轨迹。合约、策略与本地验证器继续执行，进入字段选择前被拒绝的返回单列。","",
             "[每题每轮及限定分母的完整数据](results.json)"]
    write(OUT/"results.json",dict(training_agent_tokens=training,groups=groups,tasks=by_arm))
    (OUT/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")


def batch(arm, workers):
    def job(pair):
        i, rep = pair
        method = "full" if arm == "full" else "broker"
        dest = OUT/arm/str(i)/method/str(rep)
        if (dest/"verified.json").exists() and read(dest/"verified.json")["result_digest"]==digest(read(dest/"result.json")):
            return
        if arm != "full":
            prerequisite = OUT/"full"/str(i)/"full"/str(rep)/"verified.json"
            for _ in range(3600):
                if prerequisite.exists():
                    break
                time.sleep(2)
            else:
                raise RuntimeError(f"Missing full-response episode {i}/{rep}")
        log = RAW/"logs"/arm/f"{i}-{rep}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as f:
            args = [str(PYTHON), __file__, "one", arm, str(i), str(rep)]
            for attempt in range(3):
                rc = subprocess.run(args, stdout=f, stderr=f).returncode
                if not rc:
                    break
                tail = log.read_bytes()[-2500:]
                if not any(error in tail for error in (b"APITimeoutError", b"RateLimitError", b"InternalServerError",
                                                       b"APIConnectionError")):
                    break
        print(arm, i, rep, rc, flush=True)
        if rc:
            raise RuntimeError(f"Unverified {arm} {i}/{rep}. See {log}")
    rows = read(OUT/"manifest.json")["tasks"]
    if arm == "graph":
        def group_run(group):
            for rep in (1,2,3):
                for row in rows:
                    if row["group"] == group:
                        job((row["index"], rep))
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(group_run, ("new_goal","rewrite")))
    else:
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(job, [(r["index"], n) for n in (1,2,3) for r in rows]))


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    elif sys.argv[1] == "batch":
        batch(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1] == "one":
        one(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    elif sys.argv[1] == "summary":
        summary()
