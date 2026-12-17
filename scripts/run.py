import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import training
from audit import CLIENT_ENV, local, normalize, parse, prepare, verify
from catalog import agy_models, catalog, client_path, targets
from probes import checked, effort_comparison, evaluate, plan, tokenizer_result
from report import baseline, compact, compare, history, html_report, save, select_rows
from storage import read


def check():
    probes = prepare(42)
    if len({q["expected_count"] for q in probes[:3]}) != 3:
        raise ValueError("出题异常")
    for client, event in [
        ("codex", {"type": "item.completed", "item": {"type": "command_execution"}}),
        ("agy", {"event": "step_update", "step_update": {"step_type": "run_command"}}),
    ]:
        try:
            parse(client, json.dumps(event))
        except ValueError as err:
            if str(err) != "工具或未知步骤":
                raise
        else:
            raise ValueError("未排除工具")
    for invalid in ["1,2,3", "356," * 300, "text"]:
        try:
            normalize(probes[0], invalid)
        except ValueError:
            continue
        raise ValueError("未排除异常数字")
    for level, total in [("quick", 12), ("standard", 23), ("full", 46)]:
        sheet = local("sheet", seed=1, level=level, lang="zh")
        grade = checked(
            "grade",
            text="\n".join(f"{i}: 999999999999999999" for i in range(1, total + 1)),
            seed=1,
            level=level,
        )
        if sheet["count"] != total or grade["correct"]:
            raise ValueError("判分异常")
    if checked("score", samples=[dict(values=[], expected=200)])["used_outputs"]:
        raise ValueError("异常数字未排除")
    print("通过锁版、三档题单、双重复算和工具事件排除")


def replay(path):
    data = json.loads(path.read_text())
    for i, item in enumerate(data, 1):
        rows = item["samples"]
        if len(rows) != 3:
            raise ValueError("需要三道数字挑战")
        for row in rows:
            if "values" in row:
                normalize(
                    {"expected_count": row["expected"]},
                    ",".join(map(str, row["values"])),
                )
        current = checked("score", samples=[r for r in rows if "values" in r])
        fields = (
            "builtAt",
            "method",
            "model_version",
            "decision",
            "prediction",
            "probability",
            "probability_status",
            "used_outputs",
        )
        if any(current.get(k) != item["score"].get(k) for k in fields):
            raise ValueError("复算不符")
        print(i, current["decision"], current["prediction"])


def dump(value):
    print(json.dumps(value, ensure_ascii=False))


def client_args(parser, default):
    parser.add_argument("--client", choices=["codex", "agy", "both"], default=default)
    parser.add_argument("--model")
    parser.add_argument("--channel")
    parser.add_argument("--effort")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--timeout", type=int, choices=range(30, 901), default=225, metavar="30..900")
    parser.set_defaults(against=None)


def questions(p):
    p.add_argument("--level", choices=["quick", "standard", "full"], default="quick")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--lang", choices=["zh", "en"], default="zh")


def thresholds(p):
    p.add_argument("--min-score", type=int, choices=range(101), metavar="0..100")
    p.add_argument("--min-confidence", type=int, choices=range(101), metavar="0..100")
    p.add_argument("--fail-on-change", action="store_true")
    p.add_argument("--fail-on-error", action="store_true")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "参数无效，请用 --help 核对可用选项。\n")


def options():
    parser = Parser()
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("check")
    subs.add_parser("replay").add_argument("file", type=Path)
    models = subs.add_parser("models")
    models.add_argument(
        "--client", choices=["codex", "agy", "reference", "identity"], default="codex"
    )
    models.add_argument("--match", default="")
    models.add_argument("--resolve")
    for op in ["history", "compare", "watch", "export"]:
        p = subs.add_parser(op)
        p.add_argument("runs", nargs="*" if op in ("history", "watch") else "+")
        p.add_argument("--route")
        if op == "history":
            p.add_argument("--html", action="store_true")
        if op == "watch":
            thresholds(p)
    for op in ["grade", "sheet", "verify"]:
        p = subs.add_parser(op)
        questions(p)
        if op != "sheet":
            p.add_argument("file", type=Path)
        if op == "verify":
            p.add_argument("--min-confidence", type=int, choices=range(101), metavar="0..100")
    identity = subs.add_parser("identity-sheet")
    identity.add_argument("--level", choices=["quick", "full"], default="quick")
    identity.add_argument("--lang", choices=["zh", "en"], default="zh")
    challenges = subs.add_parser("challenges")
    challenges.add_argument("--count", type=int, choices=range(1, 4), default=3)
    challenges.add_argument("--fixed", type=int, nargs="+", metavar="1..36")
    fp = subs.add_parser("detect")
    fp.add_argument("file", type=Path)
    fp.add_argument("--bank")
    fp.add_argument("--strict", action="store_true")
    subs.add_parser("tokenizer").add_argument("file", type=Path)
    anchor = subs.add_parser("baseline").add_subparsers(dest="operation", required=True)
    for op in ["pin", "check", "show"]:
        p = anchor.add_parser(op)
        p.add_argument("name")
        if op != "show":
            p.add_argument("runs", nargs="+")
            p.add_argument("--route")
        if op == "pin":
            p.add_argument("--replace", action="store_true")
    sample = subs.add_parser("sample")
    sample.add_argument("name")
    client_args(sample, "codex")
    sample.add_argument("--resume", action="store_true")
    sample.add_argument(
        "--limit", type=int, choices=range(1, 37), metavar="1..36", default=36
    )
    enroll = subs.add_parser("enroll")
    enroll.add_argument("collection")
    enroll.add_argument("label")
    enroll.add_argument("--dry-run", action="store_true")
    train = subs.add_parser("retrain")
    train.add_argument("name")
    train.add_argument("labels", nargs="+")
    live = subs.add_parser("run")
    client_args(live, "both")
    questions(live)
    thresholds(live)
    live.add_argument("--against", metavar="SLUG[@EFFORT]")
    live.add_argument("--batch", type=Path)
    live.add_argument("--count", type=int, choices=range(4), default=3)
    live.add_argument("--fixed", type=int, nargs="+", metavar="1..36")
    live.add_argument("--save-numbers", action="store_true")
    live.add_argument("--html", action="store_true", help="额外生成离线网页 report.html")
    live.add_argument("--identity", choices=["quick", "full"])
    live.add_argument(
        "--rounds", type=int, choices=range(1, 31), default=1, metavar="1..30"
    )
    live.add_argument("--context", type=int, default=0)
    live.add_argument("--tokenizer", type=int, nargs="?", const=20, default=0)
    live.add_argument("--canary", type=int, choices=range(11), default=0)
    live.add_argument("--retries", type=int, choices=range(4), default=0)
    live.add_argument("--parallel", type=int, choices=range(1, 5), default=1)
    live.add_argument("--bank")
    live.add_argument("--redraw", action="store_true")
    for flag in [
        "individual",
        "png",
        "effort-check",
        "long-output",
        "no-iq",
        "image",
        "strict",
    ]:
        live.add_argument("--" + flag, action="store_true")
    return parser.parse_args()


def catalog_view(args):
    if args.resolve:
        return dump(local("aliases", model=args.resolve))
    if args.client == "agy":
        entries = [slug + "  --model 完整 ID" for slug in agy_models(CLIENT_ENV)]
    elif args.client == "codex":
        entries = [
            slug + "  " + (",".join(levels) or "未声明档位")
            for slug, levels in catalog().items()
        ]
    elif args.client == "identity":
        entries = [json.dumps(v, ensure_ascii=False) for v in local("aliases")]
    else:
        entries = [
            json.dumps(v, ensure_ascii=False)
            for v in read(Path(__file__).parent / "vendor/data/unified_bank.json")[
                "models"
            ]
        ]
    print("\n".join(e for e in entries if args.match.lower() in e.lower()) or "无匹配")


def failed(args, row, comparison):
    score = row.get("iq", {}).get("score")
    if score is None and "iq" in row:
        score = 100 * row["iq"]["correct"] / row["iq"]["total"]
    if args.min_score is not None and (score is None or score < args.min_score):
        return True
    if args.min_confidence is not None and (
        row.get("identity", {}).get("confidence", -1) < args.min_confidence
    ):
        return True
    if args.fail_on_error and (
        not all(row.get("canary", []))
        or row["attempts"] != row["valid"]
        or row.get("fp", {}).get("decision") in ("not_model", "unscorable")
    ):
        return True
    if args.fail_on_change:
        return any(
            word in comparison for word in ("下降", "变化 -", "候选变化", "长输出变化", "路由变化", "事件模型变化")
        )
    return False


def records(args):
    all_rows = list(history())
    selected = (
        select_rows(args.runs, args.route)
        if args.runs
        else [
            r
            for _, r in all_rows
            if not args.route or r["config"]["route"] == args.route
        ]
    )
    if not selected:
        print("无历史记录")
        return int(args.action == "watch")
    if args.action == "compare":
        for row in selected:
            print(
                compact(row),
                "错题",
                row.get("iq", {}).get("missed", "未知"),
                "身份分",
                row.get("identity", {}).get("confidence", "未知"),
                "上下文",
                row.get("context", "未知"),
            )
        reference = selected[0]
        for row in selected[1:]:
            if not all(
                row["config"].get(k) == reference["config"].get(k)
                for k in ("seed", "lang", "level", "protocol", "dependencies", "probes")
            ) or not all(
                reference.get("iq", {}).get(k)
                and reference["iq"][k] == row.get("iq", {}).get(k)
                for k in ("generator", "version", "total")
            ):
                print("缺少同题证据，仅并列展示")
                continue
            print(
                "相对首组答对数变化", row["iq"]["correct"] - reference["iq"]["correct"]
            )
            for key, label in [
                ("score", "分数"),
                ("reasoning", "整卷推理 token"),
            ]:
                current = row["iq"].get(key)
                original = reference["iq"].get(key)
                if current is not None and original is not None:
                    print(label + "变化", current - original)
        return
    if args.action == "watch" and not args.runs:
        latest = next(key for key, row in reversed(all_rows) if row in selected)
        selected = [r for n, r in all_rows if n == latest and r in selected]
    alert = False
    lines = []
    for i, (name, row) in enumerate(all_rows):
        if row not in selected:
            continue
        if args.action == "export":
            dump(row)
            continue
        result = compare(row, all_rows[:i])
        lines.append(f"{name} {compact(row)} {result}")
        if args.action == "watch" and failed(args, row, result):
            alert = True
    if lines:
        report = "\n\n".join(lines)
        print(html_report(report) if getattr(args, "html", False) else report)
    return 2 if alert else 0


def version(target):
    with tempfile.TemporaryDirectory() as tmp:
        return subprocess.check_output(
            [client_path(target.client), "--version"],
            cwd=tmp,
            env=CLIENT_ENV,
            text=True,
            timeout=10,
            stderr=subprocess.DEVNULL,
        ).strip()


def configurations(args):
    if args.batch:
        if args.client != "both" or any(
            [args.model, args.channel, args.effort, args.against, args.effort_check]
        ):
            raise ValueError("批量配置需单独使用")
        rows = read(args.batch)
        if not isinstance(rows, list) or not 1 <= len(rows) <= 32:
            raise ValueError("需要 1 至 32 个配置")
        for row in rows:
            if (
                not isinstance(row, dict)
                or row.get("client") not in ("codex", "agy")
                or set(row) - {"client", "model", "channel", "effort"}
                or not all(isinstance(v, str) and v for v in row.values())
            ):
                raise ValueError("批量仅接受客户端、模型、渠道和档位")
        result = []
        for row in rows:
            result.extend(
                targets(argparse.Namespace(**{**vars(args), **row}), CLIENT_ENV)
            )
        if len(set(result)) != len(result):
            raise ValueError("重复批量配置")
        return result
    if args.effort_check:
        if (
            args.against
            or args.client == "both"
            or args.no_iq
            or args.effort not in ("high", "xhigh", "max")
        ):
            raise ValueError("档位复核需单客户端 high、xhigh 或 max 题单")
        low = argparse.Namespace(**{**vars(args), "effort": "low"})
        return targets(args, CLIENT_ENV) + targets(low, CLIENT_ENV)
    return targets(args, CLIENT_ENV)


def live(args):
    if args.min_confidence is not None and not args.identity:
        raise ValueError("身份分阈值需搭配 --identity")
    if args.min_score is not None and args.no_iq:
        raise ValueError("题单分阈值需启用 IQ")
    if args.fixed and (args.redraw or not args.count):
        raise ValueError("固定挑战需要数字题且与随机换题互斥")
    if args.save_numbers and not args.count:
        raise ValueError("留存数字需要数字挑战")
    if (
        not 0 <= args.context <= 100000
        or args.tokenizer
        and not 4 <= args.tokenizer <= 60
    ):
        raise ValueError("上下文 0 至 100000，分词器 4 至 60")
    if (
        args.strict
        and args.count != 3
        or not args.count
        and (args.image or args.bank or args.redraw)
    ):
        raise ValueError("严格模式需三组，图片或私库需数字挑战")
    if args.individual and args.no_iq:
        raise ValueError("逐题模式需要 IQ")
    probes = plan(args)
    bank = training.bank(args.bank)
    selected = configurations(args)
    if args.image and any(t.client != "codex" for t in selected):
        raise ValueError("图片仅支持 Codex")
    limit = (
        (1 + args.retries) * (len(probes) + (args.count if args.redraw else 0))
        + (args.tokenizer + 2 if args.tokenizer else 0)
    ) * args.rounds
    for target in selected:
        print(
            target.client,
            *target.flags() or ["客户端默认"],
            "· 最多",
            limit,
            "次",
            flush=True,
        )
    print("总上限", limit * len(selected), flush=True)
    if args.plan:
        return
    rows = []
    saved_numbers = []
    for target in selected:
        client_version = version(target)
        for index in range(1, args.rounds + 1):
            row = evaluate(target, client_version, args, probes, bank, index)
            if "samples" in row:
                saved_numbers.append({
                    "config": row["config"], "round": index, "samples": row.pop("samples")
                })
            print(compact(row), flush=True)
            rows.append(row)
    if args.effort_check:
        rows[0]["effort_check"] = effort_comparison(
            rows[: args.rounds], rows[args.rounds :]
        )
    past = list(history())
    print(save(rows, args.png, saved_numbers, html=args.html))
    for row in rows:
        if failed(args, row, compare(row, past)):
            return 2
        past.append(("本次先前轮次", row))
    return 0


def detect(args):
    data = read(args.file)
    bank = training.bank(args.bank)
    rounds = data.get("rounds", [data]) if isinstance(data, dict) else [data]
    if not isinstance(rounds, list) or not rounds:
        raise ValueError("缺少输入轮次")
    for item in rounds:
        if isinstance(item, dict):
            item = item.get("outputs", item.get("samples"))
        score_input(item, args.strict, bank)


def score_input(data, strict, bank):
    if (
        not isinstance(data, list)
        or not 1 <= len(data) <= 3
        or strict
        and len(data) != 3
    ):
        raise ValueError("需要 1 至 3 组数字，严格模式需 3 组")
    samples = []
    for row in data:
        n = row.get("expected", row.get("expected_count"))
        if type(n) is not int or not 80 <= n <= 10000:
            raise ValueError("缺少有效要求数量")
        text = row.get("text") or ",".join(map(str, row["values"]))
        samples.append(normalize(dict(expected_count=n, strict=strict), text.strip()))
    dump(checked("score", samples=samples, strict=strict, bank=bank))


def main():
    os.umask(0o077)
    args = options()
    verify()
    if not 0 < getattr(args, "seed", 1) <= 2147483647:
        raise ValueError("seed 超出范围")
    action = args.action
    if action == "check":
        return check()
    if action == "identity-sheet":
        return dump(local("identity", level=args.level, lang=args.lang))
    if action == "challenges":
        return dump(training.fixed(args.fixed, args.count) if args.fixed else local("generate", count=args.count))
    if action == "replay":
        return replay(args.file)
    if action == "models":
        return catalog_view(args)
    if action in ("history", "watch", "export", "compare"):
        return records(args)
    if action == "baseline":
        return baseline(args)
    if action == "detect":
        return detect(args)
    if action == "tokenizer":
        data = read(args.file)
        if isinstance(data, list) and len(data) == 1:
            data = data[0]
        return dump(tokenizer_result(data.get("tokenizer", data)["observations"], ""))
    if action == "run":
        return live(args)
    if action == "sample":
        selected = targets(args, CLIENT_ENV)
        if len(selected) != 1:
            raise ValueError("采样限单个配置")
        return training.collect(args, selected[0], version(selected[0]))
    if action == "enroll":
        return training.enroll(args)
    if action == "retrain":
        return training.retrain(args)
    if action == "verify":
        data = read(args.file)
        answers = data["answers"]
        level = "quick" if args.level == "quick" else "full"
        for q in local("identity", level=level, lang=args.lang):
            if not isinstance(answers.get(q["id"]), str):
                raise ValueError("缺少知识或能力答案")
        result = checked("identity", level=level, answers=answers, model="")
        dump(result)
        return 2 if result["confidence"] < (args.min_confidence or 0) else 0
    sheet = local("sheet", seed=args.seed, level=args.level, lang=args.lang)
    if action == "sheet":
        return print(sheet["prompt"])
    answers = normalize(sheet, args.file.read_text().strip())
    dump(
        checked(
            "grade",
            seed=args.seed,
            level=args.level,
            text="\n".join(answers["answers"]),
        )
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
    except (
        OSError,
        subprocess.SubprocessError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
    ):
        raise SystemExit("文件、客户端或本地数据格式异常") from None
