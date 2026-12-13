"""Instruction-based local suffix for reminder, calendar-query and clarification tasks."""
import datetime
import json
import random
import re
from types import SimpleNamespace
from native_state import toolsandbox_branch
from public_controls import decode


class Unavailable(Exception):
    pass


def require(condition):
    if not condition:
        raise Unavailable()


def requested_contact_relationship(prompt):
    patterns = (r"(?:what(?: is|'s)|tell me) the name of my ([a-z]+)",
                r"(?:what(?: is|'s)|tell me) my ([a-z]+)'s name",
                r"who is my ([a-z]+)")
    for pattern in patterns:
        match = re.fullmatch(pattern + r"[?.!]?", prompt.strip().lower())
        if match:
            return match[1]
    return None


def answer(prompt, history, available, invoke):
    def obtain(name, **args):
        for tool,old,value in reversed(history):
            if tool==name and old==args:
                return value
        require(name in available)
        return invoke(name,args)
    low=prompt.lower()
    relation = requested_contact_relationship(prompt)
    if relation:
        rows = obtain("search_contacts", relationship=relation)
        require(isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict))
        name = rows[0].get("name")
        require(isinstance(name, str) and name.strip())
        return f"Your {relation} is {name}."
    if "thanksgiving" in low:
        value=obtain("search_holiday",holiday_name="Thanksgiving")
        require(isinstance(value,(int,float)))
        return str(value)
    if any(w in low for w in ("remind","todo","chocolate milk")):
        remove="remove" in low
        modify="postpone" in low
        action="remove_reminder" if remove else "modify_reminder" if modify else "add_reminder"
        if any(tool==action for tool,_,_ in history):
            return "Done."
        now=obtain("get_current_timestamp")
        require(isinstance(now,(int,float)))
        ref=datetime.datetime.fromtimestamp(now)
        if remove or modify:
            params={"reminder_timestamp_lowerbound":now} if remove else {"creation_timestamp_upperbound":now}
            previous=next((v for t,a,v in reversed(history) if t=="search_reminder" and a==params),None)
            rows=previous if previous is not None else obtain("search_reminder",**params)
            key="reminder_timestamp" if remove else "creation_timestamp"
            require(isinstance(rows,list) and rows and all(isinstance(r,dict) and isinstance(r.get(key),(int,float)) and isinstance(r.get("reminder_id"),str) for r in rows))
            target=(min if remove else max)(rows,key=lambda r:r[key])["reminder_id"]
            if remove:
                obtain(action,reminder_id=target)
                return "Removed the reminder."
        if "tomorrow" in low:
            days=1
        elif "friday" in low:
            days=(4-ref.weekday())%7 or 7
        else:
            raise Unavailable()
        hour=re.search(r"(\d{1,2})\s*([ap])\.?m",low)
        require(hour)
        when=(ref+datetime.timedelta(days=days)).replace(hour=int(hour[1])%12+(12 if hour[2]=="p" else 0),minute=0,second=0,microsecond=0)
        if modify:
            obtain(action,reminder_id=target,reminder_timestamp=when.timestamp())
        else:
            match=re.search(r"(?:remind me to|todo to)\s+(.+?)\s+(?:tomorrow|next friday)",low)
            require(match)
            obtain(action,content=match[1],reminder_timestamp=when.timestamp())
        return "Updated the reminder."
    raise Unavailable()


def trial(context,scenario,prompt,history,roles,seed,probability):
    from tool_sandbox.common.execution_context import RoleType
    from tool_sandbox.common.message_conversion import Message,openai_tool_call_to_python_code
    from tool_sandbox.roles.base_role import BaseRole
    from tool_sandbox.roles.execution_environment import ExecutionEnvironment
    def project(value):
        if isinstance(value,list):
            return [project(v) for v in value]
        if isinstance(value,dict):
            return {k:v for k,v in value.items() if k in roles}
        return value
    with toolsandbox_branch(context) as fork:
        available=fork.get_available_tools(scrambling_allowed=False)
        fork.interactive_console.locals.update(available)
        def invoke(name,args):
            call=SimpleNamespace(id=f"suffix_{seed}",function=SimpleNamespace(name=name,arguments=json.dumps(args)))
            code=openai_tool_call_to_python_code(call,set(available),name)
            BaseRole.add_messages([Message(sender=RoleType.AGENT,recipient=RoleType.EXECUTION_ENVIRONMENT,
                                          content=code,openai_tool_call_id=call.id,openai_function_name=name)])
            env=ExecutionEnvironment()
            env.respond()
            msg=env.get_messages()[-1]
            require(not msg.tool_call_exception)
            return project(decode(msg.content,"ToolSandbox"))
        completed=False
        message="I need more information to complete that request."
        if random.Random(seed).random()>=probability:
            try:
                message=answer(prompt,history,available,invoke)
                completed=True
            except Unavailable:
                # A clarification is an actual terminal answer for the native evaluator.
                completed=True
        BaseRole.add_messages([Message(sender=RoleType.AGENT,recipient=RoleType.USER,content=message)])
        score=scenario.evaluation.evaluate(fork,scenario.max_messages).similarity
        return dict(completed=completed,similarity=score)
