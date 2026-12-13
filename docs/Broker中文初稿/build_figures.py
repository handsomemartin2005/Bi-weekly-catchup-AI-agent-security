"""Rebuild the article's vector figures from the archived graph and benchmark results."""
from pathlib import Path
from collections import Counter
import json
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.colors import ListedColormap, BoundaryNorm
from matplotlib import font_manager
import numpy as np

PAPER=Path(__file__).resolve().parent
ROOT=PAPER.parents[1]
R=ROOT/"benchmarks/results"
F=PAPER/"figures"
C="#187769"; B="#315780"; O="#bd6939"; GRAY="#778493"; INK="#243744"
font=font_manager.FontProperties(fname="C:/Windows/Fonts/msyh.ttc").get_name()
mpl.rcParams.update({"font.family":font,"pdf.fonttype":42,"axes.spines.top":False,
 "axes.spines.right":False,"axes.edgecolor":"#b6bec6","font.size":9,"axes.unicode_minus":False,
 "axes.labelcolor":INK,"text.color":INK,"xtick.color":INK,"ytick.color":INK})
def read(path):return json.loads(path.read_text(encoding="utf8"))
def save(fig,name):
    fig.savefig(F/(name+".pdf"),bbox_inches="tight",pad_inches=.07)
    plt.close(fig)
def title(ax,s):ax.set_title(s,loc="left",fontweight="bold",fontsize=10,pad=8)
def box(ax,x,y,s,color,w=.25,h=.15):
    ax.add_patch(FancyBboxPatch((x-w/2,y-h/2),w,h,boxstyle="round,pad=0.008,rounding_size=0.022",lw=.95,
                                facecolor=color+"12",edgecolor=color))
    ax.text(x,y,s,ha="center",va="center",fontsize=9)
def arrow(ax,a,b,label="",dy=.025):
    ax.annotate("",xy=b,xytext=a,arrowprops={"arrowstyle":"->","color":"#64788a","lw":1.2})
    if label:ax.text((a[0]+b[0])/2,(a[1]+b[1])/2+dy,label,ha="center",va="bottom",fontsize=7.2,
                     bbox=dict(facecolor="white",edgecolor="none",pad=.3))
def canvas(height):
    fig,ax=plt.subplots(figsize=(8,height))
    ax.set(xlim=(0,1),ylim=(0,1));ax.axis("off");return fig,ax

snap=read(ROOT/"artifacts/live/5cc895ef493861100d827baafbaaecbd2eaa15a9d79442d853235ccbd70a3b42.graph.json")
nodes=snap["nodes"]
field=next(k for k,v in nodes.items() if v==["SchemaField","OUTPUT /message/from_email"])
neighbors=[(rel,nodes[t if s==field else s],status) for s,rel,t,status in snap["edges"] if field in (s,t)]
assert all(any(n[0]==rel and n[1][1]==key for n in neighbors) for rel,key in
           [("INSTANCE_OF","from_email"),("SENSITIVE_AS","C2.EMAIL"),("CAN_BE_REPRESENTED_AS","EXACT"),("CAN_BE_REPRESENTED_AS","WITHHELD")])
fig,ax=canvas(3.0)
box(ax,.105,.53,"工具版本\nv1.0.0",B,.18,.16);box(ax,.485,.53,"输出字段实例的模式路径\n/message/from_email",C,.31,.18)
arrow(ax,(.205,.53),(.315,.53),"输出字段")
for y,s,lab,col in [(.87,"规范角色\nfrom_email","实例属于",B),(.63,"敏感子类\nC2.EMAIL","标注为",O),(.38,"候选表示\nEXACT","可表示为",C),(.13,"候选表示\nWITHHELD","可表示为",C)]:
    box(ax,.868,y,s,col,.23,.145);arrow(ax,(.65,.53),(.745,y),lab)
ax.text(.02,.035,f"运行时快照共 {len(nodes)} 个节点、{len(snap['edges']):,} 条边。图中保留一个字段的五条实际关系。",fontsize=8)
save(fig,"contract-graph")

fig,ax=canvas(3.2)
for x,y,a,b,c in [(.15,.76,"① 还原一次交付","原任务、工具、调用 ID",B),(.50,.76,"② 写成规则键","工具、结构摘要、意图词",B),(.85,.76,"③ 归并字段计划","路径、表示、来源回合",B),
 (.85,.28,"④ 新回复检索","先匹配结构，再比较意图",C),(.50,.28,"⑤ 选择候选","唯一命中或选字段兜底",C),(.15,.28,"⑥ 验证与交付","回放候选、交付并记账",C)]:
    box(ax,x,y,a+"\n"+b,c,.27,.20)
for a,b in [((.296,.76),(.355,.76)),((.646,.76),(.705,.76)),((.85,.64),(.85,.403)),((.705,.28),(.645,.28)),((.355,.28),(.296,.28))]:arrow(ax,a,b)
ax.annotate("", xy=(.15,.645), xytext=(.15,.396),
            arrowprops={"arrowstyle":"->","linestyle":"--","color":O,"lw":1.3})
ax.text(.18,.515,"整题满分后，将本轮交付用于下一轮学习",fontsize=8,color=O,va="center")
ax.text(.03,.975,"离线学习",fontsize=10,weight="bold",color=B);ax.text(.03,.48,"在线决策",fontsize=10,weight="bold",color=C)
ax.text(.02,.025,"后续增量学习仅使用已结束、满分且可归并的回合。当前回合不能为自己的在线选择提供标签。",fontsize=8)
save(fig,"training-flow")

st=read(R/"ts-semantic-expansion-01/training.json"); rr=read(R/"ts-offline-graph-01/replay.json")
fig,(a,b)=plt.subplots(1,2,figsize=(8,2.95),layout="constrained")
a.plot(range(5),[g["size"] for g in st],color=C,marker="o",lw=2)
for i,g in enumerate(st):a.annotate(str(g["size"]),(i,g["size"]),xytext=(0,7),textcoords="offset points",ha="center")
a.set(ylim=(40,98),xticks=range(5),xticklabels=["初始","＋GLM","＋GPT","＋提醒①","＋提醒②"],ylabel="已保存的计划条目");title(a,"A   按训练来源扩充计划图谱")
cases=[rr[k] for k in ("known_task","held_out_family","sequential_from_empty")]
rates=[100*x["hits"]/x["boundaries"] for x in cases]
b.barh(range(3),rates,color=[C,GRAY,B],height=.55)
for i,x in enumerate(cases):b.text(rates[i]+.6,i,f"{x['hits']}/{x['boundaries']}",va="center")
b.set(yticks=range(3),yticklabels=["同题第三次","留出整个业务族","从空图顺序学习"],xlim=(0,44),xlabel="工具回复命中率（%）");b.invert_yaxis();title(b,"B   三种离线留出方式")
save(fig,"graph-learning")

d=read(R/"ts-formal-graph-20/results.json")["episodes"]
rows=read(R/"ts-formal-graph-20/lookup/manifest.json")["tasks"]
fig,ax=plt.subplots(figsize=(8,5.2),layout="constrained")
names=["指定日创建·多轮改写","相对日期创建·多轮改写","修改近期提醒·信息不足","查询距节日天数","指定日创建·多轮","指定日创建","相对日期创建·干扰工具","距节日天数·干扰工具","按关系查姓名","按最近消息修改联系人","修改近期提醒·干扰工具","删除下一条提醒","蜂窝关闭时发消息","查昨天创建的提醒","推迟提醒","按电话删除联系人","指定日创建·干扰工具","查询感恩节日期","修改提醒·干扰工具","按昨日时间查提醒"]
arms=["full","selector","lookup","judge"]
values=[]
for row in rows:
    cells=[]
    for arm in arms:
        group=sorted((r for r in d[arm] if r["task"]==row["task_id"]),key=lambda r:r["rep"])
        assert len(group)==3
        cells.extend(r["score"] for r in group)
    values.append(cells)
im=ax.imshow(values,aspect="auto",cmap="YlGnBu",vmin=0,vmax=1)
ax.set(yticks=range(20),yticklabels=[f"{i+1:02d}  {s}" for i,s in enumerate(names)],xticks=[1,4,7,10],xticklabels=["完整回复","LLM 选字段","图谱＋兜底","再加相似判断"])
ax.xaxis.tick_top();ax.tick_params(axis="y",labelsize=7.7,length=0)
for x in [2.5,5.5,8.5]:ax.axvline(x,color="white",lw=3)
for y in np.arange(.5,20,1):ax.axhline(y,color="white",lw=.35)
cb=fig.colorbar(im,ax=ax,shrink=.66,pad=.02);cb.set_label("官方连续得分");save(fig,"task-scores")

roles=read(R/"ts-role-comparison-01/results.json");tm=roles["team"]
fig,(a,b)=plt.subplots(1,2,figsize=(8,2.85),layout="constrained")
common=set(r["task"] for r in tm["full"] if r["score"]==1)&set(r["task"] for r in tm["graph"] if r["score"]==1)
for j,(arm,label,c) in enumerate([("full","完整回复",B),("graph","复核版 Broker",C)]):
    ep=tm[arm];y=[sum(r["reader_exact"] for r in ep),sum(r["executor_exact"] for r in ep),sum(r["executor_exact"] for r in ep if r["task"] in common)]
    bars=a.bar(np.arange(3)+(j-.5)*.35,y,.34,color=c,label=label);a.bar_label(bars,padding=2)
a.set(xticks=range(3),xticklabels=["阅读者","执行者","共同成功题\n执行者"],ylabel="敏感原值次数",ylim=(0,38));a.legend(frameon=False,fontsize=8);title(a,"A   上下文间的敏感原值传播")
by_pair = {(r["task"], r["rep"]): r for r in tm["graph"]}
times = [(r["seconds"], by_pair[r["task"], r["rep"]]["seconds"]) for r in tm["full"]]
assert len(times) == len(by_pair) == 18
for x,y in times:b.plot([0,1],[x,y],color=GRAY,alpha=.5,lw=.75,marker=".",ms=4)
b.plot([0,1],np.median(times,axis=0),color=O,marker="o",lw=2,label="各组中位数")
b.set(xticks=[0,1],xticklabels=["完整回复","复核版 Broker"],xlim=(-.25,1.25),ylabel="从首个工具返回起（秒）");title(b,"B   同一任务、同次重复的耗时");b.legend(frameon=False,fontsize=8)
save(fig,"handoff-latency")

recovery=read(R/"ts-denial-recovery-01/results.json")["summary"]
fig,axs=plt.subplots(1,3,figsize=(8,2.42),layout="constrained")
for ax,(k,unit) in zip(axs,[("perfect_episodes","满分回合 / 21"),("extra_identical_reminders","新增重复提醒（条）"),("sensitive","敏感原值（次）")]):
    nums=[recovery[a][k] for a in ("original","retry","review")]
    bars=ax.bar(range(3),nums,color=[GRAY,B,C],width=.62);ax.bar_label(bars,padding=2)
    ax.set(xticks=range(3),xticklabels=["旧图谱","重判","再加复核"],ylim=(0,max(nums)*1.32+1));title(ax,unit)
save(fig,"recovery-outcomes")
models=list(roles["judge"])
fig,axs=plt.subplots(1,2,figsize=(8,2.55),layout="constrained")
for ax,kind,yes,lab in [(axs[0],"field","release","批准交付时间字段"),(axs[1],"semantic","match:","同意复用图谱方案")]:
    for i,m in enumerate(models):
        g=roles["judge"][m][kind];ok=sum(n for k,n in g["counts"].items() if k.startswith(yes))
        ax.barh(i,g["n"],color="#e7ebed",height=.57);ax.barh(i,ok,color=[C,B,O][i],height=.57)
        ax.text(g["n"]+.2,i,f"{ok}/{g['n']}",va="center",fontsize=8)
    ax.set(yticks=range(3),yticklabels=["DeepSeek","GLM","GPT"],xlim=(0,37),xlabel="相同输入上的判断次数");ax.invert_yaxis();title(ax,lab)
save(fig,"judge-decisions")


# Use the same public table cells as the manuscript. Keep undefined ratios missing.
import re
benchmarks=["ToolSandbox","AgentDojo","AppWorld"]
full_success=[]; broker_success=[]; reductions=[]
for bench in benchmarks:
    report=(R/"public-formal-60"/(bench+"-report")/"report.md").read_text(encoding="utf8")
    rows=[line.split("|") for line in report.splitlines() if re.search(r"\|\s*\d+/20\s*\|",line)]
    assert len(rows)==4
    def count(row):return int(next(c for c in row if "/20" in c).split("/")[0])
    full_success.append(count(rows[0]));broker_success.append(count(rows[3]))
    if bench=="ToolSandbox": match=re.search(r"双方都成功.*?降幅 ([\d.]+)%",report)
    else:match=re.search(r"在这些题上.*?减少 ([\d.]+)%",report)
    reductions.append(float(match[1]) if match else None)
assert reductions==[89.8,32.9,None]
fig,(a,b)=plt.subplots(1,2,figsize=(8,2.5),layout="constrained")
for offsets,ns,c,label in [(-.17,full_success,B,"完整回复"),(.17,broker_success,C,"Broker")]:
    bars=a.bar(np.arange(3)+offsets,ns,width=.32,color=c,label=label);a.bar_label(bars,padding=2)
a.set(xticks=range(3),xticklabels=benchmarks,ylim=(0,26),ylabel="成功任务数 / 20");a.legend(frameon=False,fontsize=8,ncol=2);title(a,"A   从任务初态恢复，三次内通过")
for i,v in enumerate(reductions):
    if v is None:b.text(0,i,"无共同成功题",color=GRAY,va="center")
    else:
        b.barh(i,v,height=.52,color=C);b.text(v+1,i,f"{v:.1f}%",va="center")
b.set(yticks=range(3),yticklabels=benchmarks,xlim=(0,110),ylim=(2.5,-.5),xlabel="敏感原值减少比例（%）");title(b,"B   只比较两边均成功的任务")
save(fig,"public-results")

