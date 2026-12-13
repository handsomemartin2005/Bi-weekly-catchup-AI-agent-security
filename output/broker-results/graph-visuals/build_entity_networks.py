"""Draw the archived entity graph and a trace-linked candidate subgraph."""
from collections import Counter
import json
from math import atan2, degrees

import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Circle, FancyArrowPatch
import networkx as nx
import numpy as np

from build_graphs import OUT, ROOT, load
from build_overview import TYPES
from build_pathway_gallery import TRACE, trace_data

BG, INK, MUTED = "#fcfbf8", "#193646", "#556974"
TEAL, PLUM, GOLD = "#227b70", "#79659c", "#a66a41"
plt.rcParams.update({"font.family":["Microsoft YaHei","Arial"],"svg.fonttype":"none","pdf.fonttype":42})


def canvas(title, subtitle, foot):
    fig=plt.figure(figsize=(12,7.6),facecolor=BG)
    fig.text(.048,.912,title,fontsize=23,color=INK,weight="bold")
    fig.text(.05,.861,subtitle,fontsize=11,color=MUTED)
    fig.text(.05,.046,foot,fontsize=9,color=MUTED)
    return fig


def export(fig, stem):
    for ext in ("png","pdf","svg"):
        fig.savefig(OUT/f"{stem}.{ext}",dpi=180,facecolor=BG)
    plt.close(fig)


def entity_map(graph):
    nodes=graph["nodes"]
    g=nx.Graph()
    g.add_nodes_from(nodes)
    g.add_edges_from((a,b) for a,_,b,_ in graph["edges"])
    # Pack separate connected components so weak/isolated vertices cannot stretch the main map.
    components=sorted(nx.connected_components(g), key=lambda c:(-len(c), min(c)))
    positions={}
    for i,comp in enumerate(components):
        sub=g.subgraph(sorted(comp))
        if i==0:
            pos=nx.spring_layout(sub,seed=91,iterations=170,method="force")
            xy=np.array(list(pos.values()))
            lo,hi=xy.min(axis=0),xy.max(axis=0)
            for k,v in pos.items():
                positions[k]=(v-lo)/(hi-lo)*[1.64,1.35]+[-.91,-.63]
        else:
            local=nx.circular_layout(sub)
            for k,v in local.items():
                positions[k]=np.array([.88+(i-1)%2*.08,.61-((i-1)//2)*.09])+.025*v
    assert positions.keys()==nodes.keys()
    fig=canvas("Broker 知识图谱","实体级力导向布局   /   514 个节点，2,381 条归档关系",
               "每个点对应一个归档实体，每条线对应一条关系。颜色区分节点类型，点的大小随连接数增加。")
    ax=fig.add_axes([.035,.103,.745,.70])
    ax.set_aspect("equal")
    ax.axis("off")
    ax.add_collection(LineCollection([(positions[a],positions[b]) for a,_,b,_ in graph["edges"]],
                                      colors="#587b83",linewidths=.30,alpha=.17))
    counts=Counter(v[0] for v in nodes.values())
    for i,(kind,label,color) in enumerate(TYPES):
        ids=[k for k,v in nodes.items() if v[0]==kind]
        xy=np.array([positions[k] for k in ids])
        ax.scatter(xy[:,0],xy[:,1],s=[4+5*np.sqrt(g.degree(k)) for k in ids],color=color,
                   edgecolors="white",linewidths=.32,zorder=4)
        y=.756-i*.049
        fig.text(.798,y,"●",color=color,fontsize=12)
        fig.text(.824,y,label,color=INK,fontsize=10)
        fig.text(.942,y,str(counts[kind]),ha="right",color=MUTED,fontsize=10)
    ax.autoscale_view()
    export(fig,"entity-network")


def trace_map(graph, decision, plans):
    fig=canvas("订单状态的三条候选通路","commerce.lookup   /   以订单状态和订单 ID 为中心，展开日志顺序中的方案 1、2、3",
               "实线来自字段契约；虚线来自本次执行日志。每个方案覆盖 12 个字段，图中展开其中 2 个。".replace("；","，"))
    ax=fig.add_axes([.026,.095,.948,.705])
    ax.set(xlim=(0,1060),ylim=(620,0),aspect="equal")
    ax.axis("off")
    points={}
    def node(key,x,y,r,name,color,fill,sub=""):
        points[key]=(np.array([x,y],dtype=float),r)
        ax.add_patch(Circle((x,y),r,facecolor=fill,edgecolor=color,lw=1.65,zorder=4))
        ax.text(x,y-5 if sub else y,name,ha="center",va="center",fontsize=11,
                color=color,weight="bold",zorder=5)
        if sub: ax.text(x,y+11,sub,ha="center",va="center",fontsize=7.8,color=color,zorder=5)
    def link(a,b,label,color,*,trace=False,frac=.5,offset=-8):
        p,ra=points[a]; q,rb=points[b]
        u=(q-p)/np.linalg.norm(q-p)
        start,end=p+(ra+2)*u,q-(rb+3)*u
        ax.add_patch(FancyArrowPatch(start,end,arrowstyle="-|>",mutation_scale=10,
                     linewidth=1.45,linestyle=(0,(4,2.5)) if trace else "-",color=color,zorder=1))
        mid=start+(end-start)*frac
        angle=degrees(atan2(-u[1],u[0]))
        if angle>90: angle-=180
        if angle< -90: angle+=180
        ax.annotate(label,mid,xytext=(0,offset),textcoords="offset points",ha="center",va="center",
                    rotation=angle,fontsize=8,color=color,backgroundcolor=BG,zorder=2)
    fields={v["role"]:v for v in decision["fields"].values()}
    node("status",356,238,56,"订单状态",TEAL,"#def0e9","/order/status")
    node("id",658,536,48,"订单 ID",TEAL,"#def0e9","/order/id")
    node("tool",140,154,45,"订单查询",INK,"#e9eff2","工具版本 1.0.0")
    node("role",148,344,62,"order_status",INK,"#ebf0f3","规范字段")
    node("refund",305,65,58,"退款",INK,"#ebf0f3","commerce.refund")
    rep_nodes={"BOOLEAN":(560,89,"布尔值"),"EXACT":(604,309,"原值"),
               "WITHHELD":(377,448,"暂缓"),"OPAQUE_HANDLE":(850,360,"句柄")}
    for k,(x,y,name) in rep_nodes.items():
        node(k,x,y,59 if k=="OPAQUE_HANDLE" else 44,name,PLUM,"#eee9f5",k)
    endpoints=[(198,507,"探索未获支持",GOLD,"#faf0df"),(784,110,"最终交付",TEAL,"#d8ede5"),
               (831,525,"成本剪枝",MUTED,"#eaf0f2")]
    for i,(x,y,outcome,c,fill) in enumerate(endpoints,1):
        node(i,x,y,45,f"方案 {i}",c,fill,outcome)
    gid=fields["order_status"]["node"]
    names=graph["nodes"]
    raw_edges=graph["edges"]
    assert any(b==gid and rel=="HAS_OUTPUT_FIELD" for a,rel,b,_ in raw_edges)
    assert any(a==gid and rel=="INSTANCE_OF" and names[b][1]=="order_status" for a,rel,b,_ in raw_edges)
    assert "commerce.refund" in str(fields["order_status"]["paths"])
    link("tool","status","输出字段","#70858b")
    link("status","role","规范角色","#70858b")
    link("status","refund","用作退款条件","#70858b",trace=True)
    for role,source in [("order_status","status"),("order_id","id")]:
        kinds=dict.fromkeys(p[role] for _,p,_ in plans[:3])
        for k in kinds:
            assert any(a==fields[role]["node"] and r=="CAN_BE_REPRESENTED_AS"
                       and names[b][1]==k for a,r,b,_ in raw_edges)
            link(source,k,"候选表示","#9788a4")
    seen=set()
    for i,(_,p,hist) in enumerate(plans[:3],1):
        assert hist[-1]["status"]==["EXPLORATION_UNSUPPORTED","DELIVERED","COST_BOUND"][i-1]
        for role in ("order_status","order_id"):
            k=p[role]
            if (k,i) not in seen:
                seen.add((k,i))
                link(k,i,"方案采用",endpoints[i-1][3],trace=True)
    export(fig,"candidate-entity-network")


if __name__=="__main__":
    rows=[json.loads(x) for x in TRACE.read_text(encoding="utf8").splitlines()]
    graph=load(ROOT/"artifacts/live"/(rows[0]["graph"]+".graph.json"))
    decision,plans=trace_data(rows)
    entity_map(graph)
    trace_map(graph,decision,plans)
