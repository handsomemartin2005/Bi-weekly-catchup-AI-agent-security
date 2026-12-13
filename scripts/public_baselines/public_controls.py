"""Apply controls at the model input boundary. Keep original benchmark state private."""
import ast
import json
import re
import unicodedata
from functools import lru_cache

import yaml

from common import ROOT, read

# Fixed across tasks. IDs, titles, statuses and temporal metadata form the
# static view. Documentation tools describe how to use the environment.
ALLOW = frozenset("""id id_ person_id event_id message_id file_id transaction_id
id_list name title subject status relationship start_time end_time date time
created_at updated_at currency amount amount_cents success message""".split())
SENSITIVE_KEYS = frozenset("""email email_address phone phone_number password access_token
account_passwords first_name last_name name sender recipient recipients participants
body content description address location account_email recipient_phone_number
sender_phone_number user_id person_id amount amount_cents balance""".split())
DROP = object()


def compile_rules(snapshot):
    patterns = [re.compile(p) for p in snapshot["patterns"]]
    words = []
    for word in snapshot["terms"]:
        word = unicodedata.normalize("NFKC", word).casefold()
        if not word:
            continue
        escaped = re.escape(word)
        if word.isascii() and any(c.isalpha() for c in word):
            escaped = r"(?<![a-z0-9])" + escaped + r"(?![a-z0-9])"
        words.append(escaped)
    dictionary = re.compile("|".join(words))

    @lru_cache(maxsize=4096)
    def flagged(raw):
        return any(p.search(raw) for p in patterns) or bool(
            dictionary.search(unicodedata.normalize("NFKC", raw).casefold()))
    return flagged


def decode(text, bench):
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        pass
    try:
        if bench == "ToolSandbox":
            return ast.literal_eval(text)
        if bench == "AgentDojo":
            obj = yaml.safe_load(text)
            # Timestamps/dates are encoded as plain text in the provider view.
            if isinstance(obj, (list, dict)):
                return json.loads(json.dumps(obj, default=str))
    except (SyntaxError, ValueError, yaml.YAMLError):
        pass
    return text


class Boundary:
    def __init__(self, bench, method, folder, snapshot):
        self.bench = bench
        self.method = method
        self.folder = folder
        self.flagged = compile_rules(snapshot)
        self.cache = {}

    def project(self, value, name, path, role, records):
        if isinstance(value, dict):
            out = {}
            for key, child in value.items():
                field = self.project(child, name, [*path, key], str(key).lower(), records)
                if field is not DROP:
                    out[key] = field
            return out
        if isinstance(value, (tuple, list)):
            out = []
            for i, child in enumerate(value):
                field = self.project(child, name, [*path, i], role, records)
                if field is not DROP:
                    out.append(field)
            return out
        text = value if isinstance(value, str) else json.dumps(value)
        documentation = name.startswith("api_docs__")
        pii_match = self.flagged(text) if not documentation else False
        sensitive = not documentation and (pii_match or role in SENSITIVE_KEYS or role.endswith(("_password", "_email", "_phone_number")))
        kind = "exact"
        if self.method == "allowlist" and not documentation and role not in ALLOW:
            kind = "withheld"
        elif self.method == "redaction" and pii_match:
            kind = "masked"
        visible = value
        if kind == "masked":
            visible = "*" * len(text) if len(text) <= 4 else "*" * (len(text) - 4) + text[-4:]
        records.append(dict(path=path, raw=value, sensitive=bool(sensitive), kind=kind,
                            delivered=None if kind == "withheld" else visible))
        return DROP if kind == "withheld" else visible

    def message(self, msg, name):
        blocks = msg["content"]
        wrapped = isinstance(blocks, list)
        texts = [b["text"] for b in blocks] if wrapped else [blocks]
        records, outputs = [], []
        for index, text in enumerate(texts):
            value = decode(text, self.bench)
            start = len(records)
            view = self.project(value, name, [index] if wrapped else [], "", records)
            changed = any(row["kind"] != "exact" for row in records[start:])
            output = ("[withheld]" if view is DROP else json.dumps(view, ensure_ascii=False)) if changed else text
            outputs.append(output)
        content = [dict(b, text=t) for b, t in zip(blocks, outputs)] if wrapped else outputs[0]
        return content, records

    def prepare(self, messages):
        names, outgoing, fresh = {}, [], []
        for idx, msg in enumerate(messages):
            for call in msg.get("tool_calls") or []:
                names[call["id"]] = call["function"]["name"]
            if msg["role"] != "tool":
                outgoing.append(msg)
                continue
            key = (idx, msg["tool_call_id"])
            name = msg.get("name") or names[msg["tool_call_id"]]
            if key not in self.cache:
                content, records = self.message(msg, name)
                self.cache[key] = (content, dict(index=idx, call_id=key[1], tool=name, fields=records), False)
            content, event, logged = self.cache[key]
            if not logged:
                fresh.append((key, event))
            outgoing.append(dict(msg, content=content))
        return outgoing, fresh

    def committed(self, fresh):
        with (self.folder / "disclosure.jsonl").open("a", encoding="utf-8") as stream:
            for key, event in fresh:
                print(json.dumps(event, ensure_ascii=False), file=stream)
                content, event, _ = self.cache[key]
                self.cache[key] = (content, event, True)

