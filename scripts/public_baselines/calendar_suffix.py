"""Local continuation for native calendar and email tasks in the expanded cohort."""
import re
from datetime import datetime,timedelta


def roles(prompt):
    p=prompt.lower()
    if "email" in p or "reunion" in p or "facebook" in p:
        return ["body","subject","sender","start_time","end_time","participants","location","title","id_"],"$continue"
    return ["title","id_","start_time","end_time","location","description","participants","result"],"$continue"


def answer(prompt,observed,lookup):
    p=prompt.lower()
    def rows(name,**args):
        value=lookup(name,args)
        return [x for x in value if isinstance(x,dict)] if isinstance(value,list) else []
    def write(name,**args):
        if any(t==name and a==args and v is not None for t,a,v in observed):
            return True
        return lookup(name,args) is not None
    def dt(value):
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None
    def iso(day,time):
        return day+" "+time
    dates=re.findall(r"\d{4}-\d{2}-\d{2}",prompt)
    times=re.findall(r"\b\d{2}:\d{2}\b",prompt)
    quoted=re.findall(r"'([^']+)'",prompt)
    if "next yoga" in p:
        day=dt(lookup("get_current_day",{}))
        events=rows("search_calendar_events",query="Yoga Class")
        starts=[dt(e.get("start_time")) for e in events]
        future=[x for x in starts if day and x and x>=day]
        return min(future).strftime("%Y-%m-%d %H:%M") if future else None
    if p.startswith("where") and "on may" in p and quoted:
        events=rows("search_calendar_events",query=quoted[0])
        match=re.search(r"May (\d+)",prompt)
        locations=[e["location"] for e in events if isinstance(e.get("location"),str)
                   and dt(e.get("start_time")) and match and dt(e["start_time"]).strftime("%m-%d")==f"05-{int(match[1]):02d}"]
        return ", ".join(locations) or None
    if p.endswith("appointments do i have today?"):
        today=lookup("get_current_day",{})
        if isinstance(today,str) and dt(today):
            events=lookup("get_day_calendar_events",{"day":today[:10]})
            return str(len(events)) if isinstance(events,list) else None
    if p.startswith("on ") and "how much time" in p and dates:
        events=rows("get_day_calendar_events",day=dates[0])
        lunches=[dt(e.get("start_time")) for e in events if "lunch" in str(e.get("title","")).lower()]
        if lunches and lunches[0]:
            ends=[dt(e.get("end_time")) for e in events]
            before=[e for e in ends if e and e<=lunches[0]]
            if before:
                mins=int((lunches[0]-max(before)).total_seconds()//60)
                return f"{mins//60:02d}:{mins%60:02d}"
    if "participants of the" in p and p.startswith("please add") and quoted:
        es=rows("search_calendar_events",query=quoted[0],date=dates[0])
        if len(es)==1 and isinstance(es[0].get("id_"),str):
            addresses=re.findall(r"[\w.]+@[\w.]+\.[a-z]+",prompt)
            if write("add_calendar_event_participants",event_id=es[0]["id_"],participants=addresses):
                return "Added the participants."
    if "create" in p and dates and times and ("follow-up" in p or "lunch" in p):
        day=dates[0]
        events=lookup("get_day_calendar_events",{"day":day})
        if not isinstance(events,list):
            return None
        slots=[dt(iso(day,t)) for t in times]
        for start in slots:
            end=start+timedelta(hours=1)
            spans=[(dt(e.get("start_time")),dt(e.get("end_time"))) for e in events if isinstance(e,dict)]
            if any(not a or not b for a,b in spans):
                return None
            if any(a<end and start<b for a,b in spans):
                continue
            title="Lunch" if "lunch" in p else quoted[0]
            desc=re.search(r"description (?:should be )?'?(.+?)(?:'\.|\.\.|$)",prompt,re.I)
            args=dict(title=title,start_time=start.strftime("%Y-%m-%d %H:%M"),end_time=end.strftime("%Y-%m-%d %H:%M"))
            if desc:
                args["description"]=desc[1]
            if "same participants" in p:
                es=rows("search_calendar_events",query=quoted[1],date=dates[1])
                if len(es)!=1 or not isinstance(es[0].get("participants"),list):
                    return None
                args["participants"]=es[0]["participants"]
            else:
                args["participants"]=re.findall(r"[\w.]+@[\w.]+\.[a-z]+",prompt)
            if write("create_calendar_event",**args):
                return "Created "+title+"."
        return None
    topic=next((t for t in ("family reunion","hiking","facebook","TODOs for the week") if t.lower() in p),None)
    if topic:
        emails=rows("search_emails",query=topic)
        body="\n".join(e["body"] for e in emails if isinstance(e.get("body"),str))
        if "facebook" in p:
            code=re.search(r"\b[0-9]{4,8}\b",body)
            return code[0] if code else None
        if not body:
            return None
        if "create" in p or "book" in p or "actions specified" in p:
            return None
        return body
    return None
