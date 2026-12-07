"""Format the seat itinerary and rack checklist as an offline field worksheet."""

from xml.etree import ElementTree as ET

from toneproof.exchange.paperwork import grid, label, sheet


def survey_plot(plan):
    width = 640
    height = 410
    x_max = max([1, plan["start"][0], *(row["x"] for row in plan["path"])])
    y_max = max([1, plan["start"][1], *(row["y"] for row in plan["path"])])
    scale = min((width - 75) / x_max, (height - 70) / y_max)
    def x(value):
        return 38 + value * scale
    def y(value):
        return height - 32 - value * scale

    canvas = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox="0 0 640 410",
                        role="img", attrib={"aria-label": "从入场点到各席位的测量走位路线"})
    ET.SubElement(canvas, "rect", x="31", y="24", width="580", height="364", fill="#edf2e7", stroke="#a5b8a2")
    stops = [plan["start"], *((point["x"], point["y"]) for point in plan["path"])]
    joins = " ".join(f"{x(first):.2f},{y(second):.2f}" for first, second in stops)
    ET.SubElement(canvas, "polyline", points=joins, fill="none", stroke="#426d5b", attrib={"stroke-width": "2"})
    for index, (first, second) in enumerate(stops):
        ET.SubElement(canvas, "circle", cx=f"{x(first):.2f}", cy=f"{y(second):.2f}", r="5.5",
                      fill="#ab7445" if not index else "#3e7860")
        name = str(index) + " " + plan["path"][index - 1]["seat"] if index else "开始"
        ET.SubElement(canvas, "text", x=f"{x(first) + 8:.2f}", y=f"{y(second) - 6:.2f}",
                      attrib={"font-size": "12", "fill": "#243b36"}).text = name
    return ET.tostring(canvas, encoding="unicode")


def survey_print(plan):
    count = plan["total"]
    ordered = ((row["position"], row["seat"], row["section"], row["x"], row["y"], row["leg_m"],
                row["recordings"], round(row["before_ms"] / 1000, 2), row["note"]) for row in plan["path"])
    output = ((row["id"], row["rack"], row["cable"], row["check"], "□") for row in plan["outputs"])
    intro = f"<p>来源测量 {label(plan['session'])} · {plan['rate']} Hz。预计录制 {count['recordings']} 段。</p>"
    intro += "<p>各次使用探针 " + "、".join(map(str, plan["frequency_hz"])) + " Hz。</p>"
    contents = ("<h2>席位走位与耗时</h2>" + survey_plot(plan) +
                grid(("顺序", "席位", "分区", "横距 m", "纵距 m", "至此距离 m", "录音数", "累计用时 s", "到场备注"), ordered) +
                "<h2>按物理输出逐路点检</h2>" + grid(("端子", "机架槽位", "线号", "复核事项", "完成"), output) +
                "<p class=signed>入场人 ____________________　　撤场人 ____________________</p>")
    return sheet(plan["title"], intro + contents)

def seat_cards(plan):
    title = plan["title"] + " · 席位点位签"
    styles = (
        "<style>.cards{display:grid;gap:10px;grid-template-columns:repeat(2,1fr)}"
        ".slip{border:1px dashed #56685e;padding:9px;break-inside:avoid}"
        ".slip h2{margin:0 0 8px}.slip p{margin:7px 0}"
        ".cable{font-size:.9em;color:#374c40}@media screen and (max-width:560px){.cards{grid-template-columns:1fr}}</style>"
    )
    content = []
    for row in plan["path"]:
        where = f"{row['x']:g} m 横距 · {row['y']:g} m 纵距 · {row['section']}"
        spot = "<p>" + label(where) + "</p>"
        checklist = []
        for output in plan["outputs"]:
            checklist.append("<li>□ " + label(output["id"]) + " <span class=cable>" +
                             label(output["cable"] + " / " + output["rack"]) + "</span></li>")
        caption = "<h2>" + str(row["position"]) + " · " + label(row["seat"]) + "</h2>"
        note = "<p>" + label(row["note"]) + "</p>" if row["note"] else ""
        card = ('<article class=slip>' + caption + spot + note + "<ul>" + "".join(checklist) + "</ul>" +
                "<p>记录编号 ____________________</p></article>")
        content.append(card)
    return sheet(title, styles + "<div class=cards>" + "".join(content) + "</div>")
