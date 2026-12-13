"""Token overlap shared by graph matching and benchmark policy lookup."""
import re


def similarity(a, b):
    first = set(re.findall(r"[a-z0-9]+", a.casefold()))
    second = set(re.findall(r"[a-z0-9]+", b.casefold()))
    union = first | second
    return len(first & second) / len(union) if union else 0.0
