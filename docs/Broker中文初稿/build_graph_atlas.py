"""Draw the archived contract network and ToolSandbox policy index with all their entries."""
from collections import defaultdict
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.collections import LineCollection
import numpy as np

PAPER = Path(__file__).resolve().parent
ROOT = PAPER.parents[1]
OUT = PAPER / "figures"
FONT = font_manager.FontProperties(fname="C:/Windows/Fonts/msyh.ttc").get_name()
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": [FONT, "Arial"], "font.size": 9, "pdf.fonttype": 42,
                     "svg.fonttype": "none", "text.color": "#173248"})
TEAL, BLUE, GOLD = "#087d72", "#315e83", "#c86d22"


def canvas(height):
    fig = plt.figure(figsize=(7.2, height), facecolor="white")
    ax = fig.add_axes([.025,.025,.95,.95])
    ax.set(xlim=(0,100), ylim=(0,100))
    ax.set_axis_off()
    return fig, ax


def export(fig, name):
    fig.savefig(OUT / (name + ".pdf"))
    fig.savefig(OUT / (name + ".svg"))
    fig.savefig(OUT / (name + ".png"), dpi=300)
    plt.close(fig)


def contract_graph():
    path = ROOT / "artifacts/live/5cc895ef493861100d827baafbaaecbd2eaa15a9d79442d853235ccbd70a3b42.graph.json"
    data = json.loads(path.read_text(encoding="utf8"))
    # Rotate each cluster around its centre on a sunflower lattice. Position is
    # categorical, independent of execution order, centrality and degree.
    groups = [
        ("SemanticConcept","语义概念",16,69,10,12,"#31746d"),
        ("SensitiveSubcategory","敏感子类",53,68,8,11,"#ba712f"),
        ("SensitiveCategory","敏感大类",78,73,3.5,4,"#ba712f"),
        ("DataSource","数据来源",94,79,1.3,2,"#62788b"),
        ("Constraint","策略约束",91,56,3,3.6,"#a76638"),
        ("Representation","候选表示",76,34,3.8,4,"#9364a4"),
        ("SchemaField","模式字段",45,35,8.5,9,"#225e8a"),
        ("CanonicalField","规范角色",65,13,5.8,5.3,"#538cab"),
        ("TaskAction","业务动作",40,11,3.5,3.3,"#60788c"),
        ("EntityType","实体类型",22,13,0,0,"#60788c"),
        ("ToolVersion","工具版本",17,36,3.5,3.5,"#376777"),
        ("Tool","工具",6,23,2.7,3.2,"#376777"),
    ]
    by_type = defaultdict(list)
    for uid,(kind,name) in data["nodes"].items():
        by_type[kind].append((name,uid))
    assert set(by_type) == {row[0] for row in groups}
    fig,ax = canvas(5.1)
    ax.text(1,99,"Broker 运行时知识图谱",fontsize=16,weight="bold",va="top")
    ax.text(1,91,"514 个节点  ·  2,381 条关系  ·  按节点类型布局",fontsize=9,va="top",color="#4b6270")
    pos = {}
    for kind, _, x, y, rx, ry, _ in groups:
        ordered = sorted(by_type[kind])
        for i,(_,uid) in enumerate(ordered):
            ang = i * np.pi * (3-np.sqrt(5))
            r = np.sqrt((i+.5)/len(ordered))
            pos[uid] = (x + rx*r*np.cos(ang), y + ry*r*np.sin(ang))
    lines = defaultdict(list)
    for start, relation, end, status in data["edges"]:
        lines[relation].append([pos[start],pos[end]])
    assert len(pos)==514 and sum(map(len,lines.values()))==2381
    for relation,segments in lines.items():
        color,opacity = {"SENSITIVE_AS":("#4b827c",.09),"CAN_BE_REPRESENTED_AS":("#797596",.10)}.get(relation,("#476779",.19))
        ax.add_collection(LineCollection(segments,colors=color,alpha=opacity,linewidths=.34,zorder=1))
    for kind,label,x,y,rx,ry,color in groups:
        coords = np.array([pos[uid] for _,uid in by_type[kind]])
        ax.scatter(coords[:,0],coords[:,1],s=10,facecolor=color,edgecolors="white",linewidths=.25,zorder=3)
        label_pos = {"Tool": (5.5, 16), "EntityType": (21.8, 7),
                     "TaskAction": (40, 4.6), "CanonicalField": (66, 4.6),
                     "SchemaField": (29.2, 46.5), "Constraint": (92.8, 47.7)}
        lx, ly = label_pos.get(kind, (x, y+ry+1.6))
        ax.text(lx,ly,f"{label}  {len(coords)}",ha="center",va="bottom",fontsize=8.6,color="#163646",weight="bold",
                bbox=dict(facecolor="white",edgecolor="none",pad=1.2),zorder=4)
    ax.text(1,1,"每个点代表一个归档节点，每条线对应一条归档关系。簇间距离仅用于排版。",fontsize=8,color="#4b6270")
    export(fig,"runtime-knowledge-network")


def policy_graph():
    path = ROOT / "benchmarks/results/ts-formal-graph-20/lookup/seed-graph.json"
    plans = json.loads(path.read_text(encoding="utf8"))["policies"]
    names = {
        "timestamp_to_datetime_info":"时间戳转日期", "add_reminder":"创建提醒",
        "datetime_info_to_timestamp":"日期转时间戳", "get_current_timestamp":"获取当前时间",
        "search_contacts":"查询联系人","search_holiday":"查询节日",
        "get_cellular_service_status":"查询蜂窝网络状态","modify_contact":"修改联系人",
        "remove_reminder":"删除提醒","search_reminder":"查询提醒",
        "modify_reminder":"修改提醒","set_cellular_service_status":"设置蜂窝网络状态",
    }
    tools=defaultdict(lambda:defaultdict(list))
    for policy in plans:
        tools[policy["tool"]][policy["context"]].append(policy)
    assert set(names)==set(tools)
    assert len(plans)==86 and sum(len(c) for c in tools.values())==32
    fig,ax=canvas(5.55)
    ax.text(1,99,"ToolSandbox 离线字段计划图谱",fontsize=16,weight="bold",va="top")
    ax.text(1,91,"正式评测开始前的快照   ·   12 种工具   /   32 个工具上下文   /   86 条计划",fontsize=9,color="#4b6270")
    for x,marker,col,label,empty in [(2,"s",BLUE,"工具",False),(18,"D","#7691a1","结构上下文",False),
                                     (41,"o",TEAL,"交付字段（17）",False),(70,"o","#798c99","暂缓全部字段（69）",True)]:
        ax.scatter(x,85,s=24,marker=marker,edgecolors=col,facecolors="white" if empty else col)
        ax.text(x+2.1,85,label,va="center",fontsize=8.5)
    for i,(tool,label) in enumerate(names.items()):
        contexts=tools[tool]
        col=i%3
        row=i//3
        left=col*33.33+1
        centre=left+15.55
        top=77-row*19.5
        total=sum(len(p) for p in contexts.values())
        ax.text(centre,top,f"{label}  ·  {total}",weight="bold",fontsize=9.1,ha="center")
        ax.scatter(centre,top-2.7,s=21,marker="s",color=BLUE,zorder=3)
        # Give each context as many leaf positions as it has distinct policies.
        gap=.7
        span=min(29,total*2.0+gap*(len(contexts)-1))
        step=(span-gap*(len(contexts)-1))/total
        cursor=centre-span/2
        for context,items in sorted(contexts.items()):
            leaves=cursor+(np.arange(len(items))+.5)*step
            mid=leaves.mean()
            ax.plot([centre,mid],[top-2.7,top-7.1],lw=.65,color="#8ba5b0",zorder=1)
            ax.scatter(mid,top-7.1,s=17,marker="D",color="#7691a1",zorder=3)
            for x,policy in zip(leaves,items):
                ax.plot([mid,x],[top-7.1,top-12.4],lw=.6,color="#8ba5b0",zorder=1)
                colr=TEAL if policy["fields"] else "#798c99"
                ax.scatter(x,top-12.4,s=13,facecolor=colr if policy["fields"] else "white",
                           edgecolor=colr,linewidth=.65,zorder=3)
            cursor+=len(items)*step+gap
    assert sum(bool(p["fields"]) for p in plans)==17
    ax.text(1,1,"每个末端圆点对应一条独立计划。空心表示该计划在这次工具回复上暂缓交付全部字段。",fontsize=8,color="#4b6270")
    export(fig,"offline-policy-network")


if __name__=="__main__":
    contract_graph()
    policy_graph()

