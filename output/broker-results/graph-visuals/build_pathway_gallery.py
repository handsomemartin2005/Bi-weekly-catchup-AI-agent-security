"""Render alternate graph layouts and the candidates in one recorded Broker decision."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import ListedColormap
from matplotlib.patches import FancyArrowPatch, Rectangle
from matplotlib.path import Path as MplPath
import numpy as np
import pymupdf
from PIL import Image

from build_graphs import OUT, ROOT, load
from build_overview import TYPES
from build_overview import overview

DEST = OUT / "pathway-gallery"
TRACE = ROOT / "artifacts/live/de3d462a-a731-4c25-b853-d0bc268ffaea.jsonl"
BG, INK, MUTED = "#fcfbf8", "#183441", "#4f6670"
TEAL, PURPLE, CLAY = "#20766c", "#75699b", "#a85e3a"
REP = {"DROP": ("移除", "#e6ebeb"), "WITHHELD": ("暂缓", "#d39870"),
       "OPAQUE_HANDLE": ("句柄", "#408c86"), "BOOLEAN": ("布尔", "#9585af"),
       "EXACT": ("原值", "#426481")}
plt.rcParams.update({"font.family":["Microsoft YaHei","Arial"], "text.color":INK,
                     "svg.fonttype":"none", "pdf.fonttype":42})


def page(title, sub):
    fig = plt.figure(figsize=(11,6.3), facecolor=BG)
    fig.text(.055,.89,title,fontsize=23,weight="bold")
    fig.text(.057,.829,sub,fontsize=11,color=MUTED)
    fig.add_artist(plt.Line2D([.055,.948],[.799,.799],transform=fig.transFigure,
                              lw=.8,color="#d2dcda"))
    return fig


def save(fig, name, pdf):
    for ext in ("png","svg"):
        fig.savefig(DEST / f"{name}.{ext}",dpi=240)
    pdf.savefig(fig)
    plt.close(fig)


def write_csv(name, rows):
    with (DEST / name).open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def graph_views(graph, pdf):
    nodes = graph["nodes"]
    names = {k:n for k,n,_ in TYPES}
    colors = {k:c for k,_,c in TYPES}
    counts = Counter(v[0] for v in nodes.values())
    rels = Counter((nodes[a][0],r,nodes[b][0]) for a,r,b,_ in graph["edges"])
    pairs = Counter()
    for (a,r,b),n in rels.items():
        pairs[a,b] += n
    order = ["SemanticConcept","SensitiveSubcategory","SensitiveCategory","DataSource",
             "Constraint","SchemaField","Representation","CanonicalField","EntityType",
             "TaskAction","ToolVersion","Tool"]
    write_csv("graph-relations.csv",[dict(source=a, relation=r, target=b, edges=n)
                                     for (a,r,b),n in rels.most_common()])
    fig=page("知识图谱中的有向连接","弧线图   /   每个圆点代表一种节点类型，箭头指向关系终点")
    ax=fig.add_axes([.069,.235,.866,.49])
    ax.set(xlim=(-.6,11.6),ylim=(-1.35,2.55))
    ax.axis("off")
    for (a,b),n in pairs.items():
        x,z=order.index(a),order.index(b)
        if x==z:
            pts=[(x-.07,.08),(x-.60,.91),(x+.60,.91),(x+.07,.08)]
        else:
            h=(.55+.37*abs(z-x)) * (1 if x<=z else -.60)
            dx=.08 if z>x else -.08
            pts=[(x+dx,.06*np.sign(h)),(x+dx,h),(z-dx,h),(z-dx,.06*np.sign(h))]
        col = TEAL if n>=1000 else PURPLE if n>=800 else "#879da2"
        path=MplPath(pts,[1,4,4,4])
        ax.add_patch(FancyArrowPatch(path=path,arrowstyle="-|>",mutation_scale=11,
                                     color=col,linewidth=.65+np.log10(n)*.63,alpha=.93,zorder=1))
    for i,k in enumerate(order):
        ax.scatter(i,0,s=105,facecolor=colors[k],edgecolor=BG,linewidth=1.2,zorder=4)
        ax.text(i,-1.55,names[k],ha="center",fontsize=10,clip_on=False)
        ax.text(i,-1.87,str(counts[k]),ha="center",fontsize=9,color=MUTED,clip_on=False)
    fig.text(.057,.068,"圆点下方为节点数。同向、同类型端点的边合并绘制，线宽随关系数对数增长。",fontsize=10,color=MUTED)
    save(fig,"01-type-arcs",pdf)

    fig=page("哪些节点类型之间存在关系？","有向邻接矩阵   /   行是起点，列是终点。格内数字为原始关系条数。")
    src=[k for k in order if any(a==k for a,b in pairs)]
    dst=[k for k in order if any(b==k for a,b in pairs)]
    ax=fig.add_axes([.16,.22,.78,.51])
    for i,a in enumerate(src):
        for j,b in enumerate(dst):
            n=pairs[a,b]
            color = ("#f0f2f0" if not n else "#23776e" if n>=800 else "#a2c8bd" if n>=80 else "#d1e2dc")
            ax.add_patch(Rectangle((j-.485,i-.47),.97,.94,fc=color,ec="none"))
            if n: ax.text(j,i,f"{n:,}",ha="center",va="center",fontsize=12,weight="bold",color="white" if n>=800 else INK)
    ax.set(xlim=(-.5,len(dst)-.5),ylim=(len(src)-.5,-.5))
    ax.set_xticks(range(len(dst)),[names[k] for k in dst],fontsize=10)
    ax.set_yticks(range(len(src)),[names[k] for k in src],fontsize=11)
    ax.tick_params(length=0,pad=7)
    ax.spines[:].set_visible(False)
    fig.text(.057,.087,f"共 {len(nodes)} 个节点，{sum(pairs.values()):,} 条关系。空格为零；仅展示有出边的行和有入边的列。".replace("；","，"),fontsize=10,color=MUTED)
    save(fig,"02-directed-matrix",pdf)


def trace_data(rows):
    first=[r for r in rows if r["step"]==1]
    decision,=[r for r in first if r["event"]=="decision"]
    sets,=[r["sets"] for r in first if r["event"]=="proposals"]
    history=defaultdict(list)
    for r in first:
        if r["event"]=="set": history[r["id"]].append(r)
    plans=[]
    for key, members in sets.items():
        record={}
        for option in members:
            candidate=decision["candidates"][option]
            for fid in candidate["fields"]:
                role=decision["fields"][fid]["role"]
                assert role not in record
                record[role]=candidate["kind"]
        assert len(record)==len(decision["fields"])
        plans.append((key,record,history[key]))
    return decision,plans


def dependency_view(decision,pdf):
    fig=page("订单查询结果如何支撑后续操作","字段依赖图   /   commerce.lookup   /   展开本次决策中记录的五条依赖路径")
    ax=fig.add_axes([.057,.13,.89,.60])
    ax.set(xlim=(0,1),ylim=(0,1))
    ax.axis("off")
    fields=[(v["role"],p) for v in decision["fields"].values() for p in v["paths"]]
    rows=[(role,p[2].split(" · ")) for role,p in fields]
    roles=list(dict.fromkeys(role for role,_ in rows))
    ys=dict(zip(roles,np.linspace(.81,.16,len(roles))))
    targets={"commerce.refund":.66,"commerce.status":.22}
    fig.text(.065,.742,"查询返回字段",fontsize=11,color=MUTED)
    fig.text(.422,.742,"下游参数或条件",fontsize=11,color=MUTED)
    fig.text(.771,.742,"依赖该字段的工具",fontsize=11,color=MUTED)
    for role,y in ys.items():
        ax.text(.01,y,role,fontsize=14,va="center",color=TEAL,weight="bold")
    for (role,(tool,arg)),y in zip(rows,np.linspace(.86,.10,len(rows))):
        col=TEAL if tool=="commerce.refund" else PURPLE
        ax.annotate("",(.40,y),(.185,ys[role]),arrowprops=dict(arrowstyle="-|>",lw=1.35,color=col))
        ax.text(.41,y,arg,fontsize=11,va="center")
        ax.annotate("",(.79,targets[tool]),(.64,y),arrowprops=dict(arrowstyle="-|>",lw=1.35,color=col))
    for tool,y in targets.items():
        ax.text(.80,y,tool,va="center",fontsize=13,weight="bold",color=TEAL if tool.endswith("refund") else PURPLE)
    fig.text(.057,.06,"order_id 同时用于退款和状态查询。order_status 用于判断退款条件。图中省略各路径共有的中间事实和成功条件。",fontsize=10,color=MUTED)
    save(fig,"03-field-paths",pdf)


def candidate_views(plans,pdf):
    roles=["order_id","order_status","amount_cents","currency","lookup_ok","phone","supplier_email","sku","notes","customer_email","ssn","service_token"]
    states=[hist[-1]["status"] for _,_,hist in plans]
    totals=Counter(states)
    assert totals=={"DELIVERED":1,"EXPLORATION_UNSUPPORTED":1,"COST_BOUND":32}
    short={"DELIVERED":"最终交付","EXPLORATION_UNSUPPORTED":"探索未获支持","COST_BOUND":"成本剪枝"}
    write_csv("candidate-plans.csv",[dict(plan=i,proposal_id=key,outcome=states[i-1],**p)
                                     for i,(key,p,_) in enumerate(plans,1)])
    fig=page("34 个候选方案分别保留哪些字段？","候选方案矩阵   /   每列是一个完整方案，每行是一个返回字段，颜色表示交付方式")
    ax=fig.add_axes([.19,.235,.755,.48])
    kinds=list(REP)
    matrix=[[kinds.index(p[role]) for _,p,_ in plans] for role in roles]
    ax.pcolormesh(range(34),range(12),matrix,shading="nearest",vmin=-.5,vmax=4.5,
                  cmap=ListedColormap([REP[k][1] for k in kinds]),edgecolors=BG,linewidth=.5)
    ax.invert_yaxis()
    ax.set_yticks(range(12),roles,fontsize=9)
    ax.set_xticks(range(34),[str(i+1) for i in range(34)],fontsize=7)
    ax.set_xlabel("候选方案（按日志顺序）",fontsize=10,labelpad=6)
    ax.tick_params(length=0,pad=4)
    ax.spines[:].set_visible(False)
    delivered=states.index("DELIVERED")
    ax.add_patch(Rectangle((delivered-.5,-.5),1,12,fc="none",ec=INK,lw=1.8,clip_on=False))
    for i,(kind,(name,col)) in enumerate(REP.items()):
        fig.text(.19+i*.145,.755,"■",fontsize=12,color=col)
        fig.text(.212+i*.145,.757,name,fontsize=10)
    fig.text(.057,.077,"黑框为最终交付方案。方案 1 进入探索后未获支持，方案 3–34 在成本剪枝阶段停止。",fontsize=10,color=MUTED)
    save(fig,"04-candidate-matrix",pdf)

    fig=page("哪些候选通路走到了交付？","候选筛选树   /   合成退款任务的首步查询   /   同一次决策的 34 个完整提案")
    ax=fig.add_axes([.055,.17,.90,.53])
    ax.set(xlim=(0,1),ylim=(0,1))
    ax.axis("off")
    def label(x,y,title,detail,col):
        ax.text(x,y,title,fontsize=14,weight="bold",color=col,va="center")
        ax.text(x,y-.105,detail,fontsize=10,va="center",color=MUTED)
    def edge(a,b,col):
        ax.annotate("",xy=b,xytext=a,arrowprops=dict(arrowstyle="-|>",color=col,lw=1.4))
    label(.005,.54,"34 个方案","覆盖全部 12 个字段",INK)
    label(.251,.68,"2 个进入探索","同一检查点回放",TEAL)
    label(.251,.22,"32 个成本剪枝","方案 3–34",MUTED)
    edge((.145,.54),(.24,.68),TEAL)
    edge((.145,.54),(.24,.22),"#96a4a5")
    for state,y,num,col in [("DELIVERED",.88,2,TEAL),("EXPLORATION_UNSUPPORTED",.48,1,CLAY)]:
        hist=plans[states.index(state)][2]
        explored=next(r for r in hist if "successes" in r)
        label(.493,y,f"方案 {num}  ·  {explored['successes']}/{explored['trials']}",
              "探索获支持" if num==2 else "探索未获支持",col)
        edge((.414,.68),(.48,y),col)
    hist=plans[delivered][2]
    confirmed=next(r for r in hist if r["status"]=="CONFIRMATION_SUPPORTED")
    label(.779,.88,f"确认 {confirmed['successes']}/{confirmed['trials']}","最终交付",TEAL)
    edge((.69,.88),(.763,.88),TEAL)
    fig.text(.057,.10,"方案 1 暂缓订单 ID、状态、金额和币种。方案 2 对订单 ID、金额、币种使用句柄，将状态转为布尔值。",fontsize=10,color=MUTED)
    fig.text(.057,.055,"探索与确认的分数为成功回放次数 / 回放总次数。",fontsize=9,color=MUTED)
    save(fig,"05-search-tree",pdf)


if __name__=="__main__":
    DEST.mkdir(exist_ok=True)
    events=[json.loads(line) for line in TRACE.read_text(encoding="utf8").splitlines()]
    graph=load(ROOT / "artifacts/live" / (events[0]["graph"]+".graph.json"))
    decision,plans=trace_data(events)
    with PdfPages(DEST/"graph-and-pathways.pdf") as book:
        graph_views(graph,book)
        dependency_view(decision,book)
        candidate_views(plans,book)
    overview()
    pdf_file = DEST / "graph-and-pathways.pdf"
    with pymupdf.open() as collection:
        for source in (OUT / "runtime-overview.pdf", pdf_file):
            with pymupdf.open(source) as pages:
                collection.insert_pdf(pages)
        assert len(collection) == 6
        sheet = Image.new("RGB", (1540, 1320), "#f6f5f1")
        for i, p in enumerate(collection):
            pix = p.get_pixmap(matrix=pymupdf.Matrix(.96, .96))
            sheet.paste(Image.frombytes("RGB", (pix.width, pix.height), pix.samples),
                        (i % 2 * 770, i // 2 * 440))
        sheet.save(DEST / "gallery.png")
        collection.save(pdf_file, garbage=4, deflate=True)
