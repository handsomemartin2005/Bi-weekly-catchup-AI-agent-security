"""Draw the type-level chord diagram from every archived edge."""
from collections import Counter, defaultdict
import math

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.path import Path
from matplotlib.patches import PathPatch, Wedge

from build_graphs import OUT, ROOT, load

TYPES = [
    ("SemanticConcept", "语义概念", "#19746e"),
    ("SensitiveSubcategory", "敏感子类", "#d2865b"),
    ("SensitiveCategory", "敏感大类", "#e6ae7e"),
    ("DataSource", "数据来源", "#ac8c72"),
    ("Constraint", "策略约束", "#bd947c"),
    ("TaskAction", "业务动作", "#8292a4"),
    ("Representation", "候选表示", "#817bb0"),
    ("SchemaField", "模式字段", "#466b9b"),
    ("CanonicalField", "规范字段", "#829ebb"),
    ("EntityType", "实体类型", "#96afb8"),
    ("ToolVersion", "工具版本", "#698789"),
    ("Tool", "工具", "#98aaa2"),
]
INK, GREY = "#172e39", "#556873"


def polar(angle, radius):
    return np.array([math.cos(angle), math.sin(angle)]) * radius


def chord(ax, start, end, colour):
    vertices = [polar(start[0], .96)]
    codes = [Path.MOVETO]
    for a, b, target in [(start[0], start[1], end[0]), (end[0], end[1], start[0])]:
        for angle in np.linspace(a, b, 36)[1:]:
            vertices.append(polar(angle, .96))
            codes.append(Path.LINETO)
        vertices.extend([polar(b, .39), polar(target, .39), polar(target, .96)])
        codes.extend([Path.CURVE4] * 3)
    vertices.append(vertices[0])
    codes.append(Path.CLOSEPOLY)
    ax.add_patch(PathPatch(Path(vertices, codes), facecolor=colour, alpha=.56,
                           edgecolor="white", linewidth=.35))


def overview():
    archive = next((ROOT / "artifacts/live").glob("5cc895*.graph.json"))
    graph = load(archive)
    nodes = graph["nodes"]
    counts = Counter(v[0] for v in nodes.values())
    links = Counter((nodes[a][0], r, nodes[b][0]) for a, r, b, _ in graph["edges"])
    total = sum(links.values())
    types = [key for key, _, _ in TYPES]
    assert set(types) == set(counts)
    incident = defaultdict(list)
    for (src, rel, dst), count in links.items():
        incident[src].append((types.index(dst), (src, rel, dst), 0, count))
        incident[dst].append((types.index(src), (src, rel, dst), 1, count))
    plt.rcParams.update({"font.family": ["Microsoft YaHei", "Arial"], "pdf.fonttype": 42, "svg.fonttype": "none"})
    fig = plt.figure(figsize=(11, 6.2), facecolor="#fcfbf8")
    ax = fig.add_axes([.045, .06, .62, .74], aspect="equal")
    ax.set(xlim=(-1.64, 1.64), ylim=(-1.25, 1.25))
    ax.axis("off")
    gap, pad = .026, .054
    scale = (2*math.pi - len(types)*(gap + pad)) / (2*total)
    coords, labels = {}, []
    angle = math.radians(63)
    for key, name, color in TYPES:
        begin = angle
        angle += pad/2
        for _, link, end, count in sorted(incident[key], reverse=True):
            stop = angle + count*scale
            coords[link, end] = (angle, stop)
            angle = stop
        angle += pad/2
        ax.add_patch(Wedge((0, 0), 1, math.degrees(begin), math.degrees(angle),
                           width=.027, color=color, lw=0))
        labels.append(((begin+angle)/2, key, name, color))
        angle += gap
    for link, count in links.most_common():
        color = {"SENSITIVE_AS":"#77aca2", "CAN_BE_REPRESENTED_AS":"#a49cca"}.get(link[1], "#b3bfc6")
        chord(ax, coords[link, 0], coords[link, 1], color)
    for side in (-1, 1):
        group = sorted([z for z in labels if int(np.sign(math.cos(z[0]))) == side],
                       key=lambda z: math.sin(z[0]))
        y_positions = [math.sin(z[0])*1.11 for z in group]
        for i in range(1,len(group)):
            y_positions[i] = max(y_positions[i], y_positions[i-1]+.15)
        for i in reversed(range(len(group))):
            ceiling = 1.13 if i==len(group)-1 else y_positions[i+1]-.15
            y_positions[i] = min(y_positions[i], ceiling)
        for (angle,key,name,color), y in zip(group,y_positions):
            x0,y0 = polar(angle,1.013)
            ax.plot([x0, side*1.10, side*1.135],[y0,y,y], lw=.65, color=color)
            ax.text(side*1.16,y,f"{name}  {counts[key]}",fontsize=9,va="center",
                    ha="left" if side>0 else "right",color=INK,clip_on=False)
    def text(x,y,s,**kw):
        fig.text(x,y,s,**kw)
    text(.052,.891,"Broker 运行时知识图谱",fontsize=25,weight="bold",color=INK)
    text(.054,.825,f"{len(nodes)} 个节点     /     {len(types)} 种节点类型     /     {total:,} 条关系",
         fontsize=11,color=GREY)
    fig.add_artist(plt.Line2D([.055,.953],[.788,.788], transform=fig.transFigure,color="#d9dedb",lw=.8))
    text(.707,.686,"数量最多的两组连接",fontsize=14,weight="bold",color=INK)
    for y,(link,n),color,caption in zip([.547,.347],links.most_common(2),["#237a71","#756d9d"],
                                        ["语义概念 → 敏感子类","模式字段 → 候选表示"]):
        text(.705,y,f"{n:,}",fontsize=28,color=color,weight="bold")
        text(.707,y-.052,caption,fontsize=12,color=INK)
        text(.707,y-.095,link[1],fontsize=8.6,color=GREY)
    text(.707,.12,"两组合计占全部关系的 " + f"{sum(n for _,n in links.most_common(2))/total:.1%}",
         fontsize=10,color=INK)
    text(.055,.047,"外圈标签标注各类节点数；弦带宽度对应关系条数，按两端类型和关系名称合并。".replace("；","。"),
         fontsize=9,color=GREY)
    for ext in ("svg","png","pdf"):
        fig.savefig(OUT / f"runtime-overview.{ext}", dpi=240, facecolor=fig.get_facecolor())
    plt.close(fig)


if __name__ == "__main__":
    overview()
