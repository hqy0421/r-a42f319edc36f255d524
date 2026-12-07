"""Portable paperwork and a published archive tied to one measurement revision."""

import csv
from hashlib import sha256
from html import escape
from io import BytesIO, StringIO
import json
import math
from zipfile import ZIP_DEFLATED, ZipFile

from toneproof.audition import evaluation
from toneproof.audition.reports import report_summary
from toneproof.calibration.workbench import electrical


def label(value):
    return escape(str(value) if value is not None else "—", quote=True)


def as_row(values, name):
    return "<tr>" + "".join(f"<{name}>{label(value)}</{name}>" for value in values) + "</tr>"


def grid(headers, rows):
    return "<table><thead>" + as_row(headers, "th") + "</thead><tbody>" + "".join(
        as_row(row, "td") for row in rows
    ) + "</tbody></table>"


def sheet(title, content):
    style = (
        "html{color:#193731;font:11pt system-ui}body{margin:14mm}"
        "h1{font-size:22pt}h2{font-size:14pt;margin-top:1.5em}"
        "table{border-collapse:collapse;width:100%;margin:9px 0 14px}"
        "td,th{border:1px solid #8c9a90;text-align:left;padding:5px 8px}"
        "th{background:#e9efec}thead{display:table-header-group}"
        "tr{break-inside:avoid}strong{font-weight:700}.signed{border-bottom:1px solid;padding:5px}"
        "@media print{body{margin:0}}"
    )
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>' + label(title) +
            "</title><style>" + style + "</style><body><h1>" + label(title) + "</h1>" + content + "</body></html>")


def read_rows(session, report):
    for seat in report["seats"]:
        for point in seat["points"]:
            values = point["actual"], point["reference"]
            yield (seat["id"], point["hz"],
                   *(round(math.hypot(*pair), 6) for pair in values),
                   round(point["error"], 8), point["tolerance"], "达标" if point["pass"] else "超限")


def channel_rows(session, plan):
    for row in electrical(session, plan):
        budget = row.get("delay_budget")
        if budget is None:
            existing, total, scope = "—", "—", "未登记"
        else:
            existing = budget["existing"]
            total = f'{row["total_delay"]} / {budget["total_limit"]}'
            scope = "已含在测量中" if budget["in_measurement"] else "未计入测量，整链试听补入"
        yield (row["output"], row["delay"], round(row["delay_ms"], 4), existing, total, scope,
               row["polarity"], "、".join(f"{a}–{b}" for a, b in row["bands"]) or "静音",
               "、".join(map(str, row["enabled"])) or "无")


def note_rows(notes):
    for row in notes:
        stop = "开放" if row["closed"] is None else row["closed"]["by"] + " 已复核"
        yield (row["id"], row["created"], row["kind"], row["seat"], row["hz"], row["author"], row["text"], stop)


def evaluation_sheet(session, plan, revision, released, report, notes):
    sid = session["id"]
    status = "已发布" if released else "工作草稿"
    summary = report_summary(report)
    intro = (f"<p>测量 {label(sid)} · 修订 {revision} · {status} · {session['rate']} Hz。</p>"
             f"<p>核对 {summary['count']} 个席位探针，其中 {len(summary['outliers'])} 个超限。</p>")
    body = grid(("端子", "新增样本", "新增 ms", "既有样本", "总延时 / 上限", "旧延时口径",
                 "极性", "启用区间 Hz", "实际开通的探针"), channel_rows(session, plan))
    coverage = grid(("席位", "频率 Hz", "实际幅值", "参考幅值", "误差", "容限", "结论"), read_rows(session, report))
    log = grid(("序号", "UTC 时间", "类别", "席位", "频率 Hz", "记录者", "说明", "状态"), note_rows(notes))
    return sheet(f"{sid} · 校音交接第 {revision} 稿", intro + "<h2>端子设置</h2>" + body +
                 "<h2>席位达标核对</h2>" + coverage + "<h2>现场笔记</h2>" + log +
                 "<p class=signed>设备复核 ____________________　　现场交接 ____________________</p>")


def artifact_bytes(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n"


def seat_csv(report, session):
    target = StringIO(newline="")
    writer = csv.writer(target)
    writer.writerow(("seat", "hz", "actual_gain", "reference_gain", "error", "tolerance", "result"))
    for row in read_rows(session, report):
        writer.writerow(row)
    return target.getvalue().encode("utf-8-sig")


def console_archive(session, plan, revision, released_table, notes):
    report = evaluation(session, plan)
    pack = {
        "table.json": released_table.encode("utf-8"),
        "report.json": artifact_bytes(report),
        "observations.json": artifact_bytes(notes),
        "seats.csv": seat_csv(report, session),
        "handover.html": evaluation_sheet(session, plan, revision, True, report, notes).encode("utf-8"),
    }
    info = {
        "session": session["id"], "revision": revision, "rate": session["rate"], "outputs": session["outputs"],
        "table_sha256": sha256(pack["table.json"]).hexdigest(), "records": len(notes),
        "files": {name: {"sha256": sha256(data).hexdigest(), "bytes": len(data)} for name, data in pack.items()},
    }
    pack["manifest.json"] = artifact_bytes(info)
    result = BytesIO()
    with ZipFile(result, "w", compression=ZIP_DEFLATED, compresslevel=6) as bundle:
        for name, payload in pack.items():
            bundle.writestr(name, payload)
    return result.getvalue()


def measurement_sheet(session, view):
    stats = view["counts"]
    note = (f"<p>{label(session['id'])} · {view['rate']} Hz · {len(view['seats'])} 席 · "
            f"{len(view['outputs'])} 端子。全部 {stats['cells']} 对中有 {stats['silent']} 对没有非零实测脉冲。</p>")
    probes = ((row["hz"], row["cycles"], row["frames"], round(row["ms"], 4), row["level"]) for row in view["probes"])
    rows = ((item["seat"], item["output"], item["taps"], item["first"],
             item["last"], round(item["energy"], 6), item["peak"]) for item in view["matrix"])
    budgets = ((row["output"], row["existing"], row["total_limit"],
                "已含在测量响应中" if row["in_measurement"] else "未计入测量，整链试听补入")
               for row in session["delay_budget"])
    return sheet(f"{session['id']} · 采集验收单", note + "<h2>探针长度</h2>" +
                 grid(("频率 Hz", "周期", "样本", "时间 ms", "播放电平"), probes) +
                 "<h2>机架既有延时登记</h2>" +
                 grid(("端子", "既有延时样本", "总延时上限", "旧延时口径"), budgets) +
                 "<h2>席位与端子实测</h2>" + grid(("席位", "端子", "脉冲数", "最早样本", "最后样本", "平方和", "带符号峰值"), rows))
