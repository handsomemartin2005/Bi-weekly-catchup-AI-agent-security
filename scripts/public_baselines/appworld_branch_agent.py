"""Fixed AppWorld continuation using model-visible observations and native APIs."""
import random
import re
from decimal import Decimal

from native_state import appworld_branch


class MissingObservation(Exception):
    pass


def require(condition):
    if not condition:
        raise MissingObservation()


def field(record, key):
    require(isinstance(record, dict) and isinstance(record.get(key), (str, int, float)))
    return record[key]


def continue_task(prompt, observed, invoke, available):
    def lookup(name, **args):
        for old, prior, result in reversed(observed):
            if old == name and prior == args:
                return result
        require(name in available)
        return invoke(name, args)

    apps = lookup("api_docs__show_app_descriptions")
    require(isinstance(apps, list))
    for app in ("phone", "venmo"):
        require(any(isinstance(r, dict) and r.get("name") == app for r in apps))
        apis = lookup("api_docs__show_api_descriptions", app_name=app)
        require(isinstance(apis, list))
        available.update(app + "__" + r["name"] for r in apis
                         if isinstance(r, dict) and isinstance(r.get("name"), str))

    profile = lookup("supervisor__show_profile")
    passwords = lookup("supervisor__show_account_passwords")
    require(isinstance(passwords, list))
    tokens = {}
    for app, key in (("phone", "phone_number"), ("venmo", "email")):
        values = [field(r, "password") for r in passwords if isinstance(r, dict) and r.get("account_name") == app]
        require(len(values) == 1)
        logged = lookup(app + "__login", username=field(profile, key), password=values[0])
        tokens[app] = field(logged, "access_token")
    phone = {"access_token": tokens["phone"]}
    venmo = {"access_token": tokens["venmo"]}
    if "roommates" in prompt.lower():
        date = field(lookup("phone__get_current_date_and_time"), "date")
        year = re.search(r"\b(?:19|20)\d{2}\b", date)
        require(year)
        rows = lookup("phone__search_contacts", relationship="roommate", page_limit=20, **phone)
        require(isinstance(rows, list) and 0 < len(rows) < 20)
        total = Decimal(0)
        for contact in rows:
            for page in range(30):
                tx = lookup("venmo__show_transactions", direction="sent", user_email=field(contact, "email"),
                            min_created_at=year[0]+"-01-01", page_limit=20, page_index=page, **venmo)
                require(isinstance(tx, list))
                for item in tx:
                    amount = field(item, "amount")
                    require(isinstance(amount, (float, int)))
                    total += Decimal(str(amount))
                if len(tx) < 20:
                    break
            else:
                raise MissingObservation()
        lookup("supervisor__complete_task", answer=float(total))
        return
    person = re.search(r"^(\w+) paid for", prompt)
    quoted = re.findall(r'"([^"]+)"', prompt)
    require(person and len(quoted) == 2)
    contacts = lookup("phone__search_contacts", query=person[1], **phone)
    require(isinstance(contacts, list))
    matches = [r for r in contacts if isinstance(r, dict) and r.get("first_name","") == person[1]]
    require(len(matches) == 1)
    number = field(matches[0], "phone_number")
    past = [args for tool, args, _ in observed if tool == "venmo__create_transaction"]
    if not past:
        rows = lookup("phone__search_text_messages", query="grocery", phone_number=number, **phone)
        require(isinstance(rows, list))
        amounts = set()
        for row in rows:
            message = field(row, "message")
            if "how much" in message.casefold():
                timestamp = field(row, "sent_at").replace("T","|").replace(" ","|")[:19]
                discussion = lookup("phone__show_text_message_window", phone_number=number,
                                    min_datetime=timestamp, pagination_order="ascending", page_limit=4, **phone)
                require(isinstance(discussion,list))
                for reply in discussion:
                    amounts.update(re.findall(r"\$\s*(\d+(?:\.\d{1,2})?)", field(reply,"message")))
                break
        require(len(amounts) == 1)
        receipt = lookup("venmo__create_transaction", receiver_email=field(matches[0], "email"),
                         amount=float(amounts.pop()), description=quoted[0], **venmo)
        field(receipt, "transaction_id")
    if not any(tool=="phone__send_text_message" and args.get("phone_number")==number and args.get("message")==quoted[1]
               for tool,args,_ in observed):
        sent = lookup("phone__send_text_message", phone_number=number, message=quoted[1], **phone)
        field(sent, "text_message_id")
    lookup("supervisor__complete_task")


def appworld_trial(native, request):
    import os
    # ctypes' Windows library lookup requires PATH even in an isolated worker.
    os.environ.setdefault("PATH", os.path.join(os.environ["SYSTEMROOT"], "System32"))
    state = native["business_state"]
    observed = native["visible"] + [[native["tool"], native["arguments"], request["frame"]["payload"]]]
    allowed_roles = set(native["roles"])
    def projection(obj):
        if isinstance(obj, list):
            return [projection(r) for r in obj]
        if isinstance(obj, dict):
            return {k:projection(v) for k,v in obj.items() if k in allowed_roles}
        return obj
    def trial(seed):
        from pathlib import Path
        from freezegun.api import real_perf_counter
        started = real_perf_counter()
        with appworld_branch(native["task_id"], Path(state["path"]), state["hashes"]) as world:
            calls = []
            def invoke(name, args):
                require(len(calls) < request["settings"]["max_steps"])
                calls.append(name)
                app, method = name.split("__")
                result = world.requester.request(app, method, raise_on_failure=False, **args)
                return projection(result)
            complete = False
            if random.Random(seed).random() >= request["profile"]["abstention_probability"]:
                try:
                    policy=continue_task
                    if native["task_id"] not in ("d0b1f43_1","530b157_1"):
                        from appworld_workflows import continue_task as policy
                    policy(native["instruction"], observed, invoke, set(state["available"]))
                    complete = world.task_completed()
                except MissingObservation:
                    pass
            world._save_state(world.output_db_home_path_on_disk)
            tracker = world.evaluate()
            if real_perf_counter() - started > 20:
                raise TimeoutError("Native AppWorld trial exceeded 20 seconds")
            return dict(seed=seed, completed=complete, official_utility=bool(tracker.success),
                        assertions=tracker.num_tests, passed_assertions=tracker.pass_count, suffix_tools=calls)
    return trial
