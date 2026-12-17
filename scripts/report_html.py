"""Render a self-contained report from the same summaries as report.md."""

import base64
import datetime as dt
import hashlib
import math
from collections import Counter
from html import escape

from fingerprint_view import FIXED, MATCH, NEAR, WARNING, fingerprint, percentage

CSS = """
* { box-sizing: border-box; min-width: 0 }
body {
  margin: 0; color: #142c43; background: #f1f5f8;
  font: 15px/1.55 system-ui, "PingFang SC", sans-serif;
  overflow-wrap: anywhere; font-variant-numeric: tabular-nums;
  --muted: #50667b; --line: #dce5ed; --accent: #08746d;
}
main { max-width: 1160px; margin: auto; padding: 32px 28px }
header, .title, .line, h2 { display: flex; align-items: center; gap: 12px }
header, .line { justify-content: space-between; flex-wrap: wrap }
h1, h2, h3, h4, p, dl, dd { margin: 0 }
h1 { font-size: 29px; letter-spacing: .02em }
h1::before {
  content: ""; display: inline-block; vertical-align: .05em;
  width: 6px; height: 14px; border-radius: 2px; margin-right: 26px;
  background: #13877f; box-shadow: 9px -6px #13877f, 18px -11px #13877f;
}
header p, footer, dt, .muted { color: var(--muted); font-size: 14px }
header p { display: flex; flex-wrap: wrap; gap: 4px 20px }
aside { margin: 14px 0 22px; padding: 12px 16px; border-radius: 10px;
  background: #e1efef; color: #224f54; font-size: 14px }
h2 { font-size: 19px; margin: 22px 0 12px }
h2::after { content: ""; height: 1px; background: #cedae3; flex: 1 }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; align-items: start }
article {
  padding: 20px 24px 0; background: white; border-radius: 16px;
  border: 1px solid var(--line); box-shadow: 0 3px 12px #17314608;
}
article:only-child { grid-column: 1 / -1 }
article:nth-child(even) { --accent: #395bba }
h3 { font-size: 21px; line-height: 1.35 }
.title::before { content: ""; width: 5px; height: 23px; border-radius: 4px;
  background: var(--accent); flex: none }
.stats { display: grid; grid-template-columns: repeat(3, 1fr);
  margin-top: 18px; background: #f4f7fa; border-radius: 10px; padding: 14px 0 }
.stats div { padding: 0 14px }
.stats div + div { border-left: 1px solid var(--line) }
.stats dd { font-weight: 650; font-size: 24px; line-height: 1.4 }
.stats .score { color: var(--accent) }
small { font-size: 14px; font-weight: 500; color: var(--muted) }
h4 { font-size: 16px; margin: 18px 0 10px }
.bar { display: grid; grid-template-columns: 38% 1fr 26%;
  align-items: center; gap: 10px; margin: 8px 0; font-size: 14px }
.badge { font-size: 13px; font-weight: 600; border-radius: 6px; padding: 3px 9px;
  background: #eef2f6; color: var(--muted) }
.match { background: #e1f4ee; color: #06645c }
.near { background: #eaf0ff; color: #304f9b }
.warning { background: #fff2c2; color: #784708 }
.fingerprint { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px }
.fingerprint + .bar { margin-top: 0 }
p.badge { margin-top: 8px }
.bar b { text-align: right; font-weight: 600 }
progress { appearance: none; width: 100%; height: 9px; border: 0;
  border-radius: 10px; background: #e8eef3; color: var(--accent) }
progress::-webkit-progress-bar { border-radius: 10px; background: #e8eef3 }
progress::-webkit-progress-value { border-radius: 10px; background: var(--accent) }
progress::-moz-progress-bar { border-radius: 10px; background: var(--accent) }
.facts { display: grid; grid-template-columns: 7em 1fr; gap: 7px 12px; font-size: 14px }
.route { border-top: 1px solid var(--line); padding: 14px 0; margin-top: 18px }
details { border-top: 1px solid var(--line) }
summary { padding: 13px 0; font-weight: 600; color: var(--accent); cursor: pointer }
summary:focus-visible { outline: 3px solid #3250a2; outline-offset: 2px }
details dl { padding: 4px 0 19px }
footer { margin-top: 18px }
@media (max-width: 920px) {
  .grid { grid-template-columns: minmax(0, 1fr) }
  main { max-width: 680px; padding: 22px 14px }
  article { padding: 18px 16px 0 }
  header { gap: 6px }
}
@media (max-width: 500px) {
  h1 { font-size: 25px }
  aside.warning { text-wrap: balance }
  .stats div { padding: 0 6px; text-align: center }
  .stats dd { font-size: clamp(16px, 5.2vw, 20px) }
  .stats small { display: block }
  .bar { grid-template-columns: 1fr auto; gap: 4px 10px; margin: 12px 0 }
  progress { grid-row: 2; grid-column: 1 / -1 }
  .facts { grid-template-columns: 7em 1fr; gap: 8px }
  header p span:first-child { flex-basis: 100% }
}
"""


def text(value):
    if value is None or value == "":
        return "未知"
    if isinstance(value, (list, tuple)):
        return "、".join(map(text, value)) or "未知"
    return escape(str(value))


def number(value):
    if type(value) in (int, float) and 0 <= value < math.inf:
        return value


def percent(value):
    if number(value) is not None and value <= 1:
        return f"{value:.2%}"
    return "未知"


def facts(items, style=""):
    fields = "".join(f"<dt>{text(k)}</dt><dd>{text(v)}</dd>" for k, v in items)
    return f'<dl class="facts {style}">{fields}</dl>'


def bar(label, value, maximum, formatted):
    # Only validated numeric data enters attributes. The text carries the same value.
    track = "<span></span>"
    if number(value) is not None and value <= maximum:
        track = f'<progress aria-hidden="true" max="{maximum or 1}" value="{value}"></progress>'
    return f'<div class="bar"><span>{text(label)}</span>{track}<b>{text(formatted)}</b></div>'


def candidates(view):
    style, title = {
        WARNING: ("warning", "指纹偏离"),
        NEAR: ("near", "同系波动"),
        MATCH: ("match", MATCH),
    }.get(view.verdict, ("", view.verdict))
    lines = [
        '<h4 class="fingerprint">数字指纹 · Top 3'
        f'<span class="badge {style}">{text(title)}</span></h4>'
    ]
    for item in view.top:
        lines.append(bar(item.name, item.probability, 1, percentage(item.probability)))
    for note in [*view.totals, view.note]:
        if note:
            lines.append(f'<p class="muted">{text(note)}</p>')
    if view.verdict in (NEAR, WARNING):
        message = view.verdict
        if view.verdict == WARNING and view.fixed:
            message += "。" + FIXED
        lines.append(f'<p class="badge {style}">{text(message)}</p>')
    return "".join(lines)


def measurements(logs):
    linked = [m for m in logs if m.get("state") == "已关联"]
    statuses = [m["status"] for m in linked if number(m.get("status"))]
    errors = sum(not 200 <= status < 300 for status in statuses)
    success = [m for m in linked if 200 <= (number(m.get("status")) or 0) < 300]
    delays = [m["ttft_ms"] for m in success if number(m.get("ttft_ms")) is not None]
    speeds = [
        1000 * m["out"] / m["ms"] for m in success
        if number(m.get("out")) is not None and number(m.get("ms"))
    ]
    tokens = [m["reasoning"] for m in success if number(m.get("reasoning")) is not None]
    values = (
        sum(delays) / len(delays) if delays else None,
        sum(speeds) / len(speeds) if speeds else None,
        sum(tokens) if tokens else None,
    )
    rate = f"{errors}/{len(statuses)}（{errors / len(statuses):.1%}）" if statuses else None
    details = [
        ("日志关联", f"{len(linked)}/{len(logs)}" if logs else None),
        ("关联状态", [m.get("state") for m in logs]),
        ("HTTP 错误率", rate),
        ("回退顺序", [m.get("fallback") for m in logs]),
        ("性能样本数", f"首字 {len(delays)} · 速度 {len(speeds)} · 推理 {len(tokens)}"),
    ]
    return values, details


def performance(values, maxima):
    delay, speed, tokens = values
    labels = ["平均 TTFT", "端到端速度", "推理 Token 合计"]
    formatted = [None, None, None]
    if delay is not None:
        formatted[0] = f"{delay:.1f} ms" if delay < 1000 else f"{delay / 1000:.2f} s"
    if speed is not None:
        formatted[1] = f"{speed:.2f} token/s"
    if tokens is not None:
        formatted[2] = f"{tokens:,}"
    return "".join(bar(*args) for args in zip(labels, values, maxima, formatted))


def counts(pairs):
    lines = []
    for pair in pairs or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            expected, actual = pair
            result = "未知"
            if number(expected) is not None and number(actual) is not None:
                result = "一致" if expected == actual else "不一致"
            lines.append(f"{expected if expected is not None else '未知'} / "
                         f"{actual if actual is not None else '未知'}（{result}）")
    return lines


def card(row, metrics, maxima, notes, view):
    cfg = row.get("config") or {}
    iq = row.get("iq") or {}
    fp = row.get("fp") or {}
    valid, attempts = row.get("valid"), row.get("attempts")
    rate = "未知"
    if number(attempts) and number(valid) is not None:
        rate = percent(valid / attempts).replace(".00%", "%")
    values, log_details = metrics
    routes = Counter((m or {}).get("fallback") or "未知" for m in row.get("metrics") or [])
    route = facts([
        ("网关 served", cfg.get("served")),
        ("回退证据", [f"{state} × {n}" for state, n in routes.items()]),
    ], "route")
    levels = iq.get("byLevel") or []
    if isinstance(levels, dict):
        levels = [levels.get(str(i), levels.get(i)) for i in range(1, 4)]
    difficulty = [f"L{i} {percent(v)}" for i, v in enumerate(levels, 1)]
    details = facts([
        ("请求", cfg.get("route")), ("客户端版本", cfg.get("version")),
        ("事件模型", cfg.get("observed")), *log_details,
        ("排除项", "无" if row.get("excluded") == [] else row.get("excluded")),
        ("难度正确率", difficulty),
        ("错题编号", "无" if iq.get("missed") == [] else iq.get("missed")),
        ("数字要求 / 实际", counts(row.get("numbers"))),
        ("指纹判定", fp.get("decision")), ("采用组数", fp.get("used_outputs")),
        *notes, ("样本 SHA-256", row.get("sample_sha256")),
    ])
    model = cfg.get("model") or cfg.get("route")
    return f"""
    <article>
      <div class="line"><div class="title"><h3>{text(model)}</h3></div>
        <span class="muted">{text(cfg.get('client'))} · {text(cfg.get('effort'))}</span></div>
      <dl class="stats">
        <div><dt>有效调用率</dt><dd>{rate}<small> {text(valid)}/{text(attempts)}</small></dd></div>
        <div><dt>IQ 答对</dt><dd>{text(iq.get('correct'))} <small>/ {text(iq.get('total'))} 题</small></dd></div>
        <div><dt>IQ 得分</dt><dd class="score">{text(iq.get('score'))} <small>/ 100</small></dd></div>
      </dl>
      {candidates(view)}
      <h4>性能对比</h4>{performance(values, maxima)}
      {route}
      <details><summary>查看本轮详情</summary>{details}</details>
    </article>"""


def dashboard(rows, stamp, annotations=None):
    try:
        time = dt.datetime.strptime(stamp, "%Y%m%dT%H%M%S%z").isoformat(" ")
    except (ValueError, TypeError):
        time = stamp
    groups = {}
    warnings = []
    modes, seeds = [], []
    for index, row in enumerate(rows):
        cfg = row.get("config") or {}
        modes.append(text(cfg.get("level")))
        seeds.append(text(cfg.get("seed")))
        logs = [m or {} for m in row.get("metrics") or []]
        notes = annotations[index] if annotations else []
        view = fingerprint(row)
        if view.verdict == WARNING:
            warnings.append(view)
        groups.setdefault(text(row.get("round")), []).append((row, measurements(logs), notes, view))
    sections = []
    for round_id, records in groups.items():
        maxima = [max(v or 0 for v in column) for column in zip(*(m[0] for _, m, _, _ in records))]
        cards = "".join(card(row, data, maxima, notes, view) for row, data, notes, view in records)
        sections.append(f'<section><h2>第 {round_id} 轮</h2><div class="grid">{cards}</div></section>')
    banner = ""
    if warnings:
        message = f"{len(warnings)} 项{WARNING}"
        if any(view.fixed for view in warnings):
            message += "。" + FIXED
        banner = f'<aside class="warning">{text(message)}</aside>'
    digest = base64.b64encode(hashlib.sha256(CSS.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{digest}'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>模型抽测报告</title><style>{CSS}</style></head>
<body><main>
<header><h1>模型抽测报告</h1>
<p><span>测试时间 {text(time)}</span><span>模式 {'、'.join(dict.fromkeys(modes)) or '未知'}</span>
<span>种子 {'、'.join(dict.fromkeys(seeds)) or '未知'}</span></p></header>
{banner}
<aside>候选概率只表示参考库内的相似度。served 记录网关返回的模型标识，无法据此确认远端身份、内部重试或推理预算。</aside>
{''.join(sections) or '<p>暂无抽测记录</p>'}
<footer>性能条按同轮各项最大值缩放，仅统计已关联的 HTTP 成功请求。TTFT 为首字延迟，越短越好。端到端速度取各次输出 Token 数除以总耗时的平均值。HTTP 错误率仅统计已关联且有状态码的请求。</footer>
</main></body></html>"""
