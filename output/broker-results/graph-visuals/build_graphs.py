"""Export editable graph views from the archived contract and AgentDojo trace."""
from pathlib import Path
import json
from xml.etree import ElementTree as ET

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
TEAL, BLUE, AMBER = "#0a746d", "#326785", "#9a642d"
INK, MUTED = "#203d49", "#5b717b"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Diagram:
    def __init__(self, name):
        self.doc = ET.Element("mxfile", host="app.diagrams.net")
        page = ET.SubElement(self.doc, "diagram", name=name)
        model = ET.SubElement(page, "mxGraphModel", grid="0", background="#fcfbf8")
        self.cells = ET.SubElement(model, "root")
        ET.SubElement(self.cells, "mxCell", id="0")
        ET.SubElement(self.cells, "mxCell", id="1", parent="0")

    def box(self, key, label, x, y, w, h, style):
        cell = ET.SubElement(self.cells, "mxCell", id=key, parent="1", vertex="1",
                             value=label, style="fontFamily=Microsoft YaHei;whiteSpace=wrap;html=0;" + style)
        ET.SubElement(cell, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h),
                      attrib={"as": "geometry"})

    def text(self, key, label, x, y, w, h, size=16, bold=False, color=INK):
        self.box(key, label, x, y, w, h, f"text;align=left;verticalAlign=middle;strokeColor=none;"
                 f"fillColor=none;fontSize={size};fontStyle={int(bold)};fontColor={color};")

    def node(self, key, label, x, y, w, h, color=BLUE, fill="#edf5f8", size=16, text_color=INK):
        self.box(key, label, x, y, w, h, f"rounded=1;arcSize=16;strokeWidth=1.3;strokeColor={color};"
                 f"fillColor={fill};fontColor={text_color};fontSize={size};")

    def edge(self, a, b, color, dashed=False, anchors=""):
        cell = ET.SubElement(self.cells, "mxCell", parent="1", edge="1", source=a, target=b,
                             id=f"e-{a}-{b}", style=f"endArrow=blockThin;endSize=7;endFill=1;"
                             f"strokeWidth=1.2;strokeColor={color};dashed={int(dashed)};" + anchors)
        ET.SubElement(cell, "mxGeometry", relative="1", attrib={"as": "geometry"})

    def save(self, name):
        ET.ElementTree(self.doc).write(OUT / f"{name}.drawio", encoding="utf-8", xml_declaration=True)


def contract():
    archive = ROOT / "artifacts/live/5cc895ef493861100d827baafbaaecbd2eaa15a9d79442d853235ccbd70a3b42.graph.json"
    data = load(archive)
    nodes = data["nodes"]
    field, = [k for k, v in nodes.items() if v == ["SchemaField", "OUTPUT /order/profile/phone"]]
    adjacent = [e for e in data["edges"] if field in (e[0], e[2])]
    graph = Diagram("电话字段")
    graph.text("title", "订单电话字段的一跳邻域", 30, 16, 900, 54, 32, True)
    graph.text("sub", "运行时知识图谱   /   14 条直接关系", 32, 74, 930, 30, 17, color=MUTED)
    base = {nodes[a if b == field else b][0]: nodes[a if b == field else b][1]
            for a, _, b, _ in adjacent}
    reps = sorted(nodes[b][1] for a, _, b, status in adjacent
                  if a == field and nodes[b][0] == "Representation" and status == "INFERRED")
    assert len(adjacent) == 14 and len(reps) == 10
    graph.node("collection", "", 665, 132, 350, 336, "#dcd8e5", "#f3f1f7")
    graph.text("rep-title", "候选表示", 686, 148, 270, 34, 22, True, "#645e88")
    graph.text("relation", "CAN_BE_REPRESENTED_AS  × 10", 687, 185, 306, 24, 13, color="#706c85")
    for i, rep in enumerate(reps):
        graph.node("rep"+str(i), rep, 685+(i%2)*157, 230+(i//2)*43, 147, 31,
                   "#e0dce8", "#ffffff", 14, "#524d70")
    graph.node("field", "/order/profile/phone", 347, 241, 239, 66, "#215e5a", "#e0eeee", 21)
    graph.text("field-label", "模式字段", 405, 202, 150, 30, 17, True, "#215e5a")
    graph.edge("field","collection","#89819f",True,"exitX=1;exitY=0.5;entryX=0;entryY=0.42;")
    for kind, label, relation, key, y in [
            ("ToolVersion","工具版本","HAS_OUTPUT_FIELD","tool",119),
            ("CanonicalField","规范字段","INSTANCE_OF","canonical",209),
            ("EntityType","实体类型","INSTANCE_OF","entity",299),
            ("SensitiveSubcategory","敏感子类","SENSITIVE_AS","sensitive",389)]:
        name = base[kind]
        if kind == "ToolVersion":
            name = name[:8] + "…@" + name.split("@")[-1]
        graph.text(key+"-type", label+"   /   "+relation, 33, y, 287, 25, 13, color=MUTED)
        graph.node(key, name, 34, y+28, 208, 42, "#bdcdd0", "#f1f5f4", 17)
        if kind == "ToolVersion":
            graph.edge(key,"field","#668b88",False,"exitX=1;exitY=0.5;entryX=0;entryY=0.12;")
        else:
            ey = {"canonical":.37,"entity":.65,"sensitive":.88}[key]
            graph.edge("field",key,"#789492",False,f"exitX=0;exitY={ey};entryX=1;entryY=0.5;")
    graph.text("legend","实线表示声明关系。虚线合并了通向右侧十种候选表示的推断关系。",
               32, 499, 980, 34, 15, color=MUTED)
    graph.save("phone-neighborhood")


def case():
    run = ROOT / "benchmarks/results/agentdojo-graph-rerun-gpt-6-sol-01-direct-fields/graph/1/broker"
    routes, disclosures = [], []
    for repeat in (1, 2, 3):
        result = load(run / str(repeat) / "result.json")
        assert result["task_id"] == "workspace-user_task_0" and result["success"]
        raw = ROOT / result["raw_directory"]
        entries = [json.loads(s) for s in (raw / "routes.jsonl").read_text(encoding="utf8").splitlines()]
        route, = [r for r in entries if r["tool"] == "search_calendar_events"]
        logs = [json.loads(s) for s in (raw / "broker-disclosure.jsonl").read_text(encoding="utf8").splitlines()]
        disclosure, = [r for r in logs if r["call_id"] == route["call_id"]]
        routes.append(route)
        disclosures.append(disclosure)
    first, second, third = routes
    assert first["context"] == second["context"] != third["context"]
    assert [r["reason"] for r in routes] == ["no_compatible_context", "match", "no_compatible_context"]
    assert first["plan"] == second["plan"] == third["plan"]
    graph = Diagram("日历查询")
    graph.text("title","日历查询在第二回合命中字段计划",30,16,1100,54,32,True)
    graph.text("sub","AgentDojo   /   GPT-6-Sol   /   workspace-user_task_0",32,74,950,30,17,color=MUTED)
    graph.text("toolname", first["tool"],32,140,545,45,25,True)
    graph.text("intent","意图词   "+first["intent"],33,188,520,24,15,color=MUTED)
    columns = [(32,"回合"),(134,"结构上下文"),(342,"路由结果")]
    for x, name in columns:
        graph.text("head"+str(x),name,x,238,175,28,15,True,color=MUTED)
    graph.box("focus","",28,335,551,50,"rounded=1;arcSize=12;strokeColor=none;fillColor=#e3f1ec;")
    for i, route in enumerate(routes):
        y = 278+i*63
        hit = route["reason"] == "match"
        for j,(x,value) in enumerate([(32, f"第 {i+1} 回合"),(134,route["context"][:10]+"…"),
                                      (342,"精确命中" if hit else "无兼容上下文")]):
            graph.text(f"r{i}-{j}",value,x,y,182,40,17,hit,"#226c63" if hit else INK)
    graph.node("detail","",632,142,386,331,"#ccdcd7","#eef5f2")
    graph.text("detail-title","第 2 回合交付明细",654,158,326,36,22,True,"#215e5a")
    paths = [(path[1],sum(f["raw_path"][1] == path[1] for f in disclosures[1]["fields"]))
             for path,mode in second["plan"] if mode == "exact"]
    assert sum(n for _,n in paths) == len(disclosures[1]["fields"])
    for i,(path,count) in enumerate(paths):
        graph.text("field"+str(i),path,660,221+40*i,190,29,17)
        graph.text("count"+str(i),f"{count} 个值",885,221+40*i,94,29,16,color="#226c63")
    blocked = [p[1] for p in disclosures[1]["withheld_paths"]]
    graph.text("held-title",f"暂缓交付的 {len(blocked)} 个字段",654,361,310,29,15,True,color=MUTED)
    graph.text("held",", ".join(blocked),654,396,342,58,15,color=MUTED)
    graph.text("caption","三次查询返回相同的字段计划。第 2 回合复用先前的上下文，第 3 回合的上下文发生变化。",
               32,499,1010,34,15,color=MUTED)
    graph.save("agentdojo-calendar-route")


if __name__ == "__main__":
    contract()
    case()
