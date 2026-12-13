"""Rebuild the four result figures from the benchmark reports with matplotlib."""
import csv
import json
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap, ListedColormap

OUT = Path(__file__).resolve().parent
DATA = OUT.parents[2] / "benchmarks" / "results"
INK, GREY, TEAL, PALE = "#203547", "#556674", "#116e73", "#e9eff1"
METHODS = {"full": "Vanilla", "allowlist": "Allowlist", "redaction": "Regex", "broker": "Broker"}
mpl.rcParams.update({"font.family": "Arial", "font.size": 9, "text.color": INK,
                     "axes.labelcolor": INK, "xtick.color": GREY, "ytick.color": GREY,
                     "axes.edgecolor": "#91a2aa", "axes.spines.top": False,
                     "axes.spines.right": False, "svg.fonttype": "none", "pdf.fonttype": 42})


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def canvas(title, subtitle, *, left=.16, bottom=.18):
    fig, ax = plt.subplots(figsize=(7.15, 3.75))
    fig.subplots_adjust(left=left, right=.95, top=.77, bottom=bottom)
    fig.text(.055, .92, title, fontsize=15, fontweight="bold")
    fig.text(.055, .85, subtitle, fontsize=9, color=GREY)
    return fig, ax


def export(fig, name, rows, book):
    with (OUT / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    fig.savefig(OUT / f"{name}.pdf")
    fig.savefig(OUT / f"{name}.svg")
    fig.savefig(OUT / f"{name}.png", dpi=600)
    book.savefig(fig)
    plt.close(fig)


def disclosure(report, book):
    fig, ax = canvas("Task completion and sensitive disclosures",
                     "AgentDojo  ·  GPT-6-Sol  ·  Direct delivery  ·  20 tasks, three rounds per task")
    rows = []
    for key, label in METHODS.items():
        r = report["single_agent"][key]
        x, y = r["sensitive_exact"], r["passed_tasks"]
        rows.append(dict(method=label, sensitive_exact=x, passed_tasks=y,
                         allocated_tasks=r["allocated_tasks"], passed_rounds=r["passed_rounds"],
                         verified_rounds=r["verified_rounds"]))
        color = TEAL if key == "broker" else GREY
        ax.scatter(x, y, s=76 if key == "broker" else 40, c=color,
                   marker="D" if key == "broker" else "o", zorder=3)
        ax.annotate(f"{label}  ({x:,}, {y})", (x, y), xytext=(0, 10),
                    textcoords="offset points", ha="center", color=color,
                    fontweight="bold" if key == "broker" else "normal")
    ax.set(xlim=(0, 1850), ylim=(0, 24), yticks=range(0, 21, 5),
           xticks=range(0, 1751, 250), xlabel="Sensitive exact-value deliveries across all 60 rounds",
           ylabel="Tasks passed within three rounds")
    ax.axhline(20, color=PALE, zorder=0)
    export(fig, "01-agentdojo-disclosure", rows, book)


def benchmark_success(book):
    fig, ax = canvas("Task completion across three public benchmarks",
                     "DeepSeek V4 Pro  ·  Historical fixed-sandbox protocol  ·  Tasks passed within three rounds",
                     left=.21, bottom=.18)
    root = DATA / "public-formal-60"
    rows, matrix = [], []
    for env in ("ToolSandbox", "AgentDojo", "AppWorld"):
        if env == "ToolSandbox":
            data = load(root / f"{env}-report" / "results.json")
            counts = {k: (v["passed"], len(data["tasks"])) for k, v in data["summary"].items()}
        else:
            data = load(root / f"{env}-report" / "pass-within-three.json")
            counts = {r["method"]: (r["successful_tasks"], r["successful_tasks"] + r["failed_tasks"])
                      for r in data["summary"]}
        matrix.append([counts[k][0] / counts[k][1] for k in METHODS])
        for key, method in METHODS.items():
            passed, total = counts[key]
            rows.append(dict(benchmark=env, method=method, passed=passed, total=total))
    cmap = LinearSegmentedColormap.from_list("success", ["#f3f5f5", "#91c5c3", TEAL])
    ax.pcolormesh(range(4), range(3), matrix, shading="nearest", cmap=cmap, vmin=0, vmax=1)
    ax.invert_yaxis()
    for pos, r in enumerate(rows):
        y, x = divmod(pos, len(METHODS))
        ax.text(x, y, f"{r['passed']}/{r['total']}", ha="center", va="center", fontsize=13,
                color="white" if matrix[y][x] >= .75 else INK)
    ax.set_xticks(range(4), METHODS.values())
    ax.set_yticks(range(3), ["ToolSandbox", "AgentDojo", "AppWorld"])
    ax.tick_params(length=0, pad=7)
    ax.spines[:].set_visible(False)
    export(fig, "02-public-benchmarks", rows, book)


def graph_ablation(report, book):
    r = report["exact_graph_vs_no_graph"]
    n = r["jointly_successful_rounds"]
    assert r["jointly_timed_rounds"] == n
    fig, ax = canvas("Effects of exact graph matching",
                     f"AgentDojo  ·  GPT-6-Sol  ·  Exact-match graph vs. empty graph  ·  {n} jointly successful rounds",
                     left=.24)
    labels = {"field_selector_tokens": "Selector tokens", "time": "Mean latency",
              "agent_tokens": "Agent tokens", "sensitive_exact": "Sensitive deliveries"}
    rows = []
    for i, (key, label) in enumerate(labels.items()):
        before, after = ((r["left_mean_seconds"], r["right_mean_seconds"]) if key == "time"
                         else (r["left"][key], r["right"][key]))
        delta = (after / before - 1) * 100
        ax.barh(i, delta, height=.43, color=TEAL if delta < 0 else "#b17a4d")
        ax.annotate(f"{delta:+.1f}%", (delta, i), xytext=(-5 if delta < 0 else 5, 0),
                    textcoords="offset points", ha="right" if delta < 0 else "left", va="center")
        rows.append(dict(metric=key, jointly_successful_rounds=n, empty_graph=before,
                         exact_graph=after, change_percent=delta))
    ax.axvline(0, color=INK, lw=.8)
    ax.set(xlim=(-80, 28), ylim=(3.65, -.65), xlabel="Change relative to the empty graph (%)")
    ax.set_yticks(range(4), labels.values())
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    export(fig, "03-graph-ablation", rows, book)


def cross_model(book):
    root = DATA / "common-nine-graph-direct-01"
    totals = load(root / "results.json")
    manifest = load(root / "manifest.json")
    models, cases = manifest["models"], manifest["case_ids"]
    names = [m.replace("gpt", "GPT").replace("glm", "GLM").replace("deepseek", "DeepSeek")
             .replace("gemini", "Gemini") for m in models]
    rows, matrix = [], []
    for model in models:
        outcomes = []
        for i, case in enumerate(cases):
            entry = load(root / model / f"{i:02d}.json")
            assert (entry["case"], entry["model"], entry["status"]) == (case, model, "evaluated")
            outcomes.append(int(entry["success"]))
            rows.append(dict(model=model, task=i + 1, domain=entry["domain"], case=case,
                             success=entry["success"]))
        assert sum(outcomes) == totals["models"][model]["successful"]
        matrix.append(outcomes)
    assert sum(map(sum, matrix)) == totals["successful"]
    fig, ax = canvas("Which tasks do the nine models complete?",
                     "Synthetic benchmark  ·  Same model for task execution and field selection  ·  Direct delivery",
                     left=.24, bottom=.22)
    ax.pcolormesh(range(len(cases)), range(len(models)), matrix, shading="nearest",
                  cmap=ListedColormap(["#e7dddd", TEAL]), vmin=0, vmax=1)
    ax.invert_yaxis()
    ax.set_xlim(-.55, len(cases) + 1.9)
    ax.set_yticks(range(len(models)), names)
    ax.set_xticks(range(len(cases)), [str(i + 1) for i in range(len(cases))], fontsize=7)
    for i, outcomes in enumerate(matrix):
        ax.text(len(cases) + .55, i, f"{sum(outcomes)}/{len(cases)}", ha="center", va="center", fontsize=8)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0)
    for i in range(1, len(cases)):
        ax.axvline(i - .5, lw=1.6 if rows[i]["domain"] != rows[i-1]["domain"] else .45, color="white")
    ax.hlines([i - .5 for i in range(1, len(models))], -.5, len(cases) - .5, lw=.45, color="white")
    for domain in dict.fromkeys(row["domain"] for row in rows):
        indices = [i for i in range(len(cases)) if rows[i]["domain"] == domain]
        ax.text(sum(indices)/len(indices), -.12, domain.capitalize(), transform=ax.get_xaxis_transform(),
                ha="center", va="top", fontsize=8)
    fig.text(.24, .035, "Teal = passed", color=TEAL, weight="bold")
    fig.text(.415, .035, "Pale = failed", color=GREY)
    fig.text(.95, .035, f"{totals['successful']}/{totals['evaluated']} completed", ha="right")
    export(fig, "04-model-task-outcomes", rows, book)


if __name__ == "__main__":
    summary = load(DATA / "agentdojo-parity-summary.json")
    with PdfPages(OUT / "broker-results.pdf") as pdf:
        disclosure(summary, pdf)
        benchmark_success(pdf)
        graph_ablation(summary, pdf)
        cross_model(pdf)
