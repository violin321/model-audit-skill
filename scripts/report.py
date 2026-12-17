import datetime as dt
import json
import tempfile
from html import escape
from pathlib import Path

from audit import STORE
from fingerprint_view import (
    FIXED, WARNING, fingerprint, percentage, probabilities_available, probability,
)
from probes import checked
from storage import location, locked, private, read, write


def history(store=STORE):
    if store.is_symlink():
        raise ValueError("目录异常")
    for path in sorted(store.glob("*/summary.json")):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            rows = json.loads(path.read_text())
            for row in rows:
                cfg = row["config"]
                if (
                    cfg["client"] in ("codex", "agy")
                    and isinstance(cfg["route"], str)
                    and all(key in row for key in ("valid", "attempts"))
                    and all(key in cfg for key in ("version", "seed"))
                    and isinstance(cfg.get("served", []), list)
                    and all(isinstance(value, str) for value in cfg.get("served", []))
                    and all(
                        isinstance(row.get(field, {}), dict) for field in ("iq", "fp")
                    )
                ):
                    yield path.parent.name, row
        except (OSError, TypeError, KeyError, ValueError):
            continue


def complete(row):
    iq, fp = row.get("iq", {}), row.get("fp", {})
    return (
        row.get("valid") == row.get("attempts") == 4
        and row.get("excluded") == []
        and row.get("replayed") is True
        and fp.get("used_outputs") == 3
        and iq.get("total") == 12
        and type(iq.get("correct")) is int
        and 0 <= iq["correct"] <= 12
        and bool(iq.get("generator"))
        and bool(iq.get("version"))
    )


def matching_request(a, b):
    left, right = a["config"], b["config"]
    if not all(
        left.get(k) and left[k] == right.get(k)
        for k in (
            "client",
            "version",
            "route",
            "seed",
            "level",
            "dependencies",
            "protocol",
        )
    ):
        return False
    if left.get("observed", []) != right.get("observed", []):
        return False
    for field, keys in [
        ("iq", ["generator", "version", "total"]),
        ("fp", ["method", "model_version", "builtAt"]),
    ]:
        if not all(a[field].get(k) and a[field][k] == b[field].get(k) for k in keys):
            return False
    # Protocol 1 quick sheets are deterministic under the locked generator.
    if 1 in (a.get("schema", 1), b.get("schema", 1)):
        return left["protocol"] == 1 and left["level"] == "quick"
    return (
        a.get("schema") == b.get("schema") == 2
        and isinstance(a["iq"].get("tasks"), list)
        and len(a["iq"]["tasks"]) == 12
        and a["iq"]["tasks"] == b["iq"].get("tasks")
        and all(left.get(k) == right.get(k) for k in ("model", "channel", "effort"))
    )


def known(row):
    cfg = row["config"]
    logs = row.get("metrics", [])
    return (
        row.get("schema") == 2
        and row.get("fp", {}).get("decision") == "scored"
        and cfg.get("model")
        and cfg.get("effort")
        and cfg.get("channel")
        and cfg["route"] == f"magpie/{cfg['model']} {cfg['effort']}"
        and cfg["channel"] == cfg["model"].rpartition("/")[0]
        and len(cfg.get("served", [])) == 1
        and len(logs) == 4
        and all(
            m.get("state") == "已关联"
            and m.get("served") == cfg["served"][0]
            and m.get("fallback") == "单次尝试"
            and 200 <= (m.get("status") or 0) < 300
            for m in logs
        )
    )


def compare(row, past):
    if row.get("schema") == 3:
        return trend(row, past)
    if not complete(row):
        return "缺样、异常或有失败调用，跳过趋势。"
    matches, partial = [], []
    for name, prev in past:
        if (
            not complete(prev)
            or prev["fp"].get("decision") != "scored"
            or not matching_request(row, prev)
        ):
            continue
        if not prev["config"].get("served") and not prev["config"].get("observed"):
            partial.append((name, prev))
        elif (
            known(row)
            and known(prev)
            and row["config"]["served"] == prev["config"]["served"]
        ):
            matches.append((name, prev))
    lines = []
    if row["fp"].get("decision") != "scored":
        lines.append("本轮指纹未评分，跳过趋势。")
    elif matches:
        name, prev = matches[-1]
        delta = row["iq"]["correct"] - prev["iq"]["correct"]
        lines.append(
            f"同条件历史 {len(matches)} 轮，上次 {name}，答对数变化 {delta:+d}，上次候选 {candidate(prev)}。"
        )
    else:
        lines.append("暂无可核实的同条件基线。")
    if partial:
        name, prev = partial[-1]
        lines.append(
            f"同请求历史 {name}，{prev['iq']['correct']}/12，{candidate(prev)}，实际模型或回退未知，仅供参照。"
        )
    return " ".join(lines)


def candidate(row):
    fp = row.get("fp", {})
    if fp.get("decision") == "not_model":
        return "数列分布异常（not_model），无排名或概率"
    prob = fp.get("probability")
    confidence = f"{prob:.2%}" if prob is not None else "概率不可用"
    if prob is not None and prob < 0.5:
        confidence += "（低置信）"
    return f"{fp.get('prediction') or '无候选'} {confidence}"


def telemetry(logs):
    valid = [m for m in logs if m.get("state") == "已关联"]
    statuses = [m["status"] for m in valid if m.get("status")]
    errors = sum(not 200 <= s < 300 for s in statuses)
    rate = (
        f"{errors}/{len(statuses)}（{errors / len(statuses):.1%}）"
        if statuses
        else "未知"
    )
    success = [m for m in valid if 200 <= (m.get("status") or 0) < 300]
    ttft = [m["ttft_ms"] for m in success if m.get("ttft_ms")]
    speeds = [
        1000 * m["out"] / m["ms"]
        for m in success
        if m.get("ms") and m.get("out") is not None
    ]
    reasoning = [m["reasoning"] for m in success if m.get("reasoning") is not None]

    def mean(values, unit):
        return (
            f"{sum(values) / len(values):.2f} {unit}（{len(values)} 次）"
            if values
            else "未知"
        )

    tokens = f"{sum(reasoning)} token（{len(reasoning)} 次）" if reasoning else "未知"
    routes = "、".join(m.get("fallback") or "未知" for m in logs)
    states = "、".join(m["state"] for m in logs)
    return [
        f"- 日志关联 {len(valid)}/{len(logs)}（{states}），HTTP 错误率 {rate}。回退证据依次为 {routes}。",
        f"- 平均 TTFT {mean(ttft, 'ms')}，平均端到端速度 {mean(speeds, 'token/s')}，推理合计 {tokens}。",
    ]


def usable(row):
    cfg = row["config"]
    iq = row.get("iq", {})
    if row.get("schema") != 3:
        return complete(row) and known(row)
    logs = row.get("metrics", [])
    total = iq.get("total")
    if not (
        total
        and len(iq.get("ids", [])) == total
        and len(set(iq["ids"])) == total
        and iq["correct"] + len(iq["missed"]) == total
        and row.get("replayed")
        and row["valid"] == row["attempts"] == len(logs)
        and not row["excluded"]
    ):
        return False
    if (
        "discarded_fp" in row
        or "numbers" in cfg["probes"]
        and row.get("fp", {}).get("decision") != "scored"
    ):
        return False
    return (
        cfg["client"] == "codex"
        and len(cfg["served"]) == 1
        and len(cfg["observed"]) <= 1
        and all(
            m.get("state") == "已关联"
            and m.get("served") == cfg["served"][0]
            and m.get("fallback") == "单次尝试"
            and 200 <= (m.get("status") or 0) < 300
            for m in logs
        )
    )


def condition(row):
    iq = row["iq"]
    return [row["config"], iq["version"], iq["generator"], iq["tasks"]]


def drift(row, past):
    cfg = row["config"]

    def request(config):
        return {k: v for k, v in config.items() if k not in ("observed", "served")}

    if row["valid"] != row["attempts"] or not row["valid"]:
        return ""
    signals = []
    observed = cfg.get("observed", [])
    served = cfg.get("served", [])
    if len(served) > 1:
        signals.append("同轮路由变化")
    if len(observed) > 1:
        signals.append("同轮事件模型变化")
    for _, previous in reversed(past):
        if previous["valid"] != previous["attempts"] or not previous["valid"]:
            continue
        old = previous["config"]
        if request(cfg) != request(old):
            continue
        if served and old.get("served") and served != old["served"]:
            signals.append("路由变化")
        if observed and old.get("observed") and observed != old["observed"]:
            signals.append("事件模型变化")
        if len(served) == 1 and served == old.get("served") and not row.get("iq"):
            now = row.get("fp", {})
            before = previous.get("fp", {})
            if (
                now.get("decision") == before.get("decision") == "scored"
                and now.get("prediction") != before.get("prediction")
            ):
                signals.append("候选变化")
        break
    return "、".join(signals) + "。" if signals else ""


def trend(row, past):
    prefix = drift(row, past)
    if not usable(row):
        return prefix + "仅供参照，题单、指纹或路由证据不足。"
    matches = [(n, r) for n, r in past if usable(r) and condition(row) == condition(r)]
    if not matches:
        return prefix + "暂无可核实的同条件基线。"
    last, previous = matches[-1]
    delta = row["iq"]["correct"] - previous["iq"]["correct"]
    average = sum(r["iq"]["correct"] for _, r in matches) / len(matches)
    signals = []
    if previous.get("fp", {}).get("prediction") != row.get("fp", {}).get("prediction"):
        signals.append("候选变化")
    if row.get("context") and sum(row["context"]["found"].values()) < sum(
        previous["context"]["found"].values()
    ):
        signals.append("召回下降")
    if previous.get("long_output", {}).get("exact") and not row.get(
        "long_output", {}
    ).get("exact"):
        signals.append("长输出变化")
    return prefix + (
        f"同条件历史 {len(matches)} 轮，均值 {average:.2f}，上次 {last}，答对数变化 {delta:+d}。"
        + "、".join(signals)
    )


def compact(row):
    iq = row.get("iq", {})
    cfg = row["config"]
    return (
        f"{cfg['client']} {cfg['route']} {cfg['level']} seed {cfg['seed']} "
        f"有效 {row['valid']}/{row['attempts']} 答对 {iq.get('correct', '未知')}/{iq.get('total', '未知')} "
        f"served {','.join(cfg.get('served', [])) or '未知'} {candidate(row)}"
    )


def select_rows(names, route=None):
    rows = list(history())
    chosen = []
    for key in names:
        found = [
            r
            for n, r in rows
            if n == key and (not route or route == r["config"]["route"])
        ]
        if not found:
            raise ValueError("历史名或线路未找到")
        chosen.extend(found)
    return chosen


def round_data(row):
    iq = row["iq"]
    ids = iq.get("ids") or [
        f"{kind}-L{level}-{i}" for i, (kind, level) in enumerate(iq["tasks"])
    ]
    return dict(
        tasks={
            key: [
                int(i not in iq["missed"]),
                *iq.get("tokens", {}).get(key, [None, None]),
            ]
            for i, key in enumerate(ids, 1)
        }
    )


def baseline(args):
    path = location("anchors", args.name)
    with locked(path):
        versions = read(path) if path.exists() else []
        if args.operation == "show":
            if not versions:
                raise ValueError("锚点不存在")
            for n, v in enumerate(versions, 1):
                print(
                    n,
                    v["sources"],
                    len(v["rounds"]),
                    "轮",
                    len(v["checks"]),
                    "次检查",
                    v.get("last", "未检查"),
                )
            return
        rows = select_rows(args.runs, args.route)
        if not all(usable(r) and condition(r) == condition(rows[0]) for r in rows):
            raise ValueError("需同条件、无失败、有唯一单次路由证据的有效题单")
        if not all(r.get("sample_sha256") for r in rows):
            raise ValueError("历史缺少样本摘要，无法去重")
        ids = [r["sample_sha256"] for r in rows]
        if len(set(ids)) != len(ids):
            raise ValueError("重复样本")
        rounds = [round_data(r) for r in rows]
        if args.operation == "pin":
            if versions and not args.replace:
                raise ValueError("重录需 --replace，历史版本保留")
            versions.append(
                dict(
                    condition=condition(rows[0]),
                    ids=ids,
                    sources=args.runs,
                    rounds=rounds,
                    checks=[],
                )
            )
            print("锚点版本", len(versions), "轮数", len(rounds))
        else:
            if not versions or versions[-1]["condition"] != condition(rows[0]):
                raise ValueError("锚点缺失或条件不同")
            v = versions[-1]
            if set(ids).intersection(v["ids"]):
                raise ValueError("锚点或累计检查已包含该样本")
            v["checks"].append(rounds)
            v["ids"].extend(ids)
            scan = checked("scan", anchor=v["rounds"], checks=v["checks"])
            if len(v["rounds"]) < 6:
                scan["verdict"] = "inconclusive"
            v["last"] = scan
            print(json.dumps(scan, ensure_ascii=False))
        write(path, versions)
        if args.operation == "check" and scan["verdict"] in ("suspect", "confirmed"):
            return 2


def display_row(row):
    """Fill gaps in older summaries for presentation only."""
    cfg = dict(client="未知", route="未知", level="未知", seed="未知", version="未知", observed=[])
    cfg.update(row.get("config") or {})
    cfg["served"] = cfg.get("served") or []
    view = dict(round="未知", valid="未知", attempts="未知", excluded=[], numbers="未知")
    view.update(row, config=cfg)
    if row.get("fp") is not None:
        # Sanitize presentation copies only; compact() and saved rows keep their contract.
        fp = dict(row["fp"])
        if not probabilities_available(fp):
            fp["probability"] = None
        else:
            fp["probability"] = probability(fp.get("probability"))
        view["fp"] = fp
    view["sample_sha256"] = row.get("sample_sha256") or "未知"
    view["metrics"] = [
        {**(m or {}), "state": (m or {}).get("state") or "未知"}
        for m in row.get("metrics") or []
    ]
    for key, fields in [
        ("fp", ("decision", "used_outputs")),
        ("iq", ("score", "byLevel", "missed")),
        ("tokenizer", ("status",)),
    ]:
        if row.get(key) is None:
            view.pop(key, None)
        else:
            view[key] = {**dict.fromkeys(fields, "未知"), **view[key]}
    return view


def markdown(value):
    return escape(str(value), quote=False).translate(str.maketrans({
        "|": "&#124;", "[": "&#91;", "]": "&#93;", "\n": " ", "\r": " ",
    }))


def fingerprint_lines(source):
    view = fingerprint(source)
    entries = [
        f"{i}. {markdown(c.name or '未知')} {percentage(c.probability)}"
        for i, c in enumerate(view.top, 1)
    ]
    lines = ["- 数字指纹 Top 3　" + (" · ".join(entries) or "无排名")]
    lines.extend("- " + markdown(total) for total in view.totals)
    if view.note:
        lines.append("- " + view.note)
    if view.verdict == WARNING:
        warning = WARNING + ("。" + FIXED if view.fixed else "")
        lines.append(f"- 🟡 <mark>{warning}</mark>")
    else:
        lines.append("- " + view.verdict)
    return lines


def render(rows, stamp, past, annotations=None):
    past = list(past)
    lines = [
        f"# 本机模型抽测 · {markdown(stamp)}",
        "",
        "候选概率仅反映参考库内部相似度。网关 served 为本层观测，远端实际身份、内部重试及思考预算未知。",
        "",
    ]
    views = [display_row(row) for row in rows]
    if len(rows) > 1:
        lines.extend(["|轮次|请求|有效/调用|正确/题数|候选|", "|---|---|---|---|---|"])
        for row in views:
            iq = row.get("iq", {})
            lines.append(
                f"|{markdown(row['round'])}|{markdown(row['config']['route'])}|{markdown(row['valid'])}/{markdown(row['attempts'])}|"
                f"{markdown(iq.get('correct', '未知'))}/{markdown(iq.get('total', '未知'))}|{markdown(candidate(row))}|"
            )
        lines.append("")
    for source, row in zip(rows, views):
        cfg = row["config"]
        lines += [
            f"## 第 {markdown(row['round'])} 轮 · {markdown(compact(row))}",
            "",
            markdown(f"- 版本 {cfg['version']}，事件模型 {cfg['observed'] or '未知'}。"),
            markdown(f"- 排除项 {row['excluded'] or '无'}，数字要求和实际数量 {row['numbers']}。"),
            *map(markdown, telemetry(row["metrics"])),
        ]
        notes = []
        if "discarded_fp" in row:
            lines.append("- 首轮数列分布异常，已按显式选项换题一次，本次仅供参照。")
            notes.append(("换题", "首轮数列分布异常，已换题一次，仅供参照。"))
        if "fp" in row:
            fp = row["fp"]
            lines.append(
                f"- 指纹 {markdown(fp['decision'])}，采用 {markdown(fp['used_outputs'])} 组。完整候选见 summary.json。"
            )
        lines.extend(fingerprint_lines(source))
        if "iq" in row:
            iq = row["iq"]
            lines.append(
                markdown(f"- 题单分数 {iq['score']}，各难度正确率 {iq['byLevel']}，错题 {iq['missed']}。")
            )
        for key, label in [
            ("identity", "知识与能力"),
            ("context", "上下文"),
            ("long_output", "长输出"),
            ("canary", "短指令"),
            ("effort_check", "当前与低档中位数"),
        ]:
            if key in row:
                lines.append(f"- {label} {markdown(row[key])}")
                notes.append((label, row[key]))
        if "tokenizer" in row:
            tok = row["tokenizer"]
            lines.append(markdown(f"- 分词器 {tok['status']} {tok.get('verdict', '未知')}"))
            notes.append(("分词器", [tok["status"], tok.get("verdict")]))
        try:
            comparison = compare(source, past)
        except (KeyError, TypeError, AttributeError):
            comparison = "历史字段不完整，跳过趋势。"
        if annotations is not None:
            annotations.append([*notes, ("历史对照", comparison)])
        lines.extend(
            [
                "- " + markdown(comparison),
                "- 样本摘要 SHA-256 " + markdown(row["sample_sha256"]),
                "",
            ]
        )
        past.append(("本次先前轮次", source))
    lines.append(
        "速度为输出 token 除以总耗时，HTTP 仅统计已关联状态。上下文长度为估算值。缺失证据标为未知。"
    )
    return "\n".join(lines) + "\n"


def html_report(report):
    import html

    return (
        '<!doctype html><html lang="zh"><meta charset="utf-8">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        '<title>本机模型抽测</title><pre style="white-space:pre-wrap;overflow-wrap:anywhere;'
        'max-width:80ch;margin:auto;line-height:1.75">'
        + html.escape(report)
        + "</pre></html>"
    )


def save(rows, png=False, saved_numbers=None, *, html=False):
    stamp = dt.datetime.now().astimezone().strftime("%Y%m%dT%H%M%S%z")
    annotations = [] if html else None
    report = render(rows, stamp, list(history()), annotations)
    if html:
        from report_html import dashboard

        page = dashboard(rows, stamp, annotations)
    directory = Path(tempfile.mkdtemp(prefix=stamp + "-", dir=private(STORE)))
    (directory / "report.md").write_text(report)
    if html:
        (directory / "report.html").write_text(page, encoding="utf-8")
    if saved_numbers:
        write(directory / "numbers.json", {"rounds": saved_numbers})
    write(directory / "summary.json", rows)
    if png:
        from picture import picture

        for index, row in enumerate(rows, 1):
            picture(compact(display_row(row)), directory / f"report-{index}.png")
    return directory / "report.md"
