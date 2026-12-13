"""Render the verified ToolSandbox learning curve with Matplotlib."""

import csv
import json
from pathlib import Path
import sys

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


def main(out):
    from audit_panel_alignment import require_matplotlib_panel_alignment

    rows = json.loads((out / "results.json").read_text(encoding="utf8"))
    if any(row["verified"] != row["allocated"] for row in rows):
        raise ValueError("The learning curve requires the same complete test cohort in each arm")
    sizes = [row["training_tasks"] for row in rows]
    source = []
    for row in rows:
        routes = row["routes"]
        total = row["tool_boundaries"]
        source.append(dict(
            training_tasks=row["training_tasks"], training_trajectories=row["training_trajectories"],
            plans=row["plans"], contexts=row["contexts"], tasks_evaluated=row["verified"],
            tasks_passed=row["successes"], task_pass_rate=row["successes"] / row["verified"],
            tool_responses=total, graph_exact_rate=routes.get("match", 0) / total,
            graph_reuse_rate=(routes.get("match", 0) + routes.get("semantic_match", 0)) / total,
            backup_calls=routes["backup_calls"], delivered_fields=row["delivered"],
            sensitive_exact=row["sensitive"]))
    with (out / "curve.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(source[0]))
        writer.writeheader()
        writer.writerows(source)
    mpl.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": 8, "axes.spines.top": False, "axes.spines.right": False,
        "axes.linewidth": 0.65, "pdf.fonttype": 42, "svg.fonttype": "none",
        "legend.frameon": False, "axes.titleweight": "semibold",
    })
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.65))
    fig.subplots_adjust(left=0.095, right=0.978, bottom=0.205, top=0.865, wspace=0.40)
    signal, neutral = "#235C83", "#667681"

    def plot(ax, key, color=signal, marker="o", style="-", label=None):
        ax.plot(sizes, [point[key] for point in source], color=color, marker=marker,
                linestyle=style, markersize=4, linewidth=1.45, label=label)

    plot(axes[0], "graph_reuse_rate", label="Including LLM matches")
    plot(axes[0], "graph_exact_rate", neutral, "s", "--", "Graph lookup alone")
    axes[0].legend(loc="upper left", fontsize=6.5, borderaxespad=0.4)
    plot(axes[1], "task_pass_rate")
    plot(axes[2], "sensitive_exact")
    for index, (ax, title, ylabel) in enumerate(zip(
            axes, ("Graph reuse", "Task success", "Sensitive disclosure"),
            ("Tool responses", "Official pass rate", "Raw sensitive values"))):
        ax.set_title(f"{chr(97 + index)}   {title}", loc="left", pad=8)
        ax.set_ylabel(ylabel)
        ax.set_xlabel("Training tasks")
        ax.set_xticks(sizes)
        ax.set_xlim(min(sizes) - 0.6, max(sizes) + 0.6)
        ax.grid(axis="y", color="#E1E7EB", linewidth=0.55)
        ax.set_axisbelow(True)
        ax.tick_params(length=3, width=0.65)
    axes[0].yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[1].yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[0].set_ylim(0, 1.0)
    axes[1].set_ylim(0, 1.04)
    axes[2].set_ylim(0, max(1, max(x["sensitive_exact"] for x in source) * 1.16))
    fig.canvas.draw()
    require_matplotlib_panel_alignment(fig, json_out=out / "curve.alignment.json", strict=True)
    fig.savefig(out / "curve.pdf")
    fig.savefig(out / "curve.svg")
    fig.savefig(out / "curve.png", dpi=300)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
