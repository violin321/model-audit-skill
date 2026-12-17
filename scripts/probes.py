"""Construct only built-in prompts. Keep answers in memory until grading."""

import json
import statistics
from concurrent.futures import ThreadPoolExecutor

from audit import ask, digest, local, verify
from training import fixed


def checked(op, **kwargs):
    result = local(op, **kwargs)
    if result != local(op, **kwargs):
        raise ValueError("本地复算不一致")
    return result


def plan(args):
    probes = []
    if args.count:
        challenges = fixed(args.fixed, args.count) if args.fixed else [{}] * args.count
        for challenge in challenges:
            probes.append(dict(kind="numbers", image=args.image, strict=args.strict, **challenge))
    if args.individual:
        probes.extend(
            dict(kind="individual", raw=True, **q)
            for q in local("items", seed=args.seed, level=args.level, lang=args.lang)
        )
    elif not args.no_iq:
        sheet = local("sheet", seed=args.seed, level=args.level, lang=args.lang)
        suffix = (
            "只输出 ANSWERS 段和每题一行答案。"
            if args.lang == "zh"
            else "Output only ANSWERS and numbered answers."
        )
        sheet["prompt"] += "\n" + suffix
        probes.append(dict(kind="iq", **sheet))
    if args.context:
        probes.append(
            dict(
                kind="context",
                raw=True,
                **local("context", seed=args.seed, tokens=args.context),
            )
        )
    if args.long_output:
        probes.append(dict(kind="long", raw=True, prompt=local("long")))
    if args.identity:
        for q in local("identity", lang=args.lang, level=args.identity):
            probes.append(dict(kind="identity", raw=True, **q))
    for i in range(args.canary):
        token = digest(f"{args.seed}-{i}".encode())[:10]
        probes.append(
            dict(kind="canary", raw=True, expected=token, prompt="Return only " + token)
        )
    if not probes and not args.tokenizer:
        raise ValueError("至少选择一个测试")
    return probes


def execute(target, probes, args):
    work = [p.copy() for p in probes]
    if args.count and not args.fixed:
        for item, generated in zip(work, local("generate", count=args.count)):
            item.update(generated)

    def attempt(probe):
        probe["timeout"] = args.timeout
        rows = []
        for _ in range(args.retries + 1):
            result = ask(target, probe)
            rows.append(result)
            print(
                target.route,
                probe.get("id", probe["kind"]),
                result.get("error", "有效"),
                flush=True,
            )
            if "error" not in result:
                break
        return rows

    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        attempts = list(pool.map(attempt, work))
    return [(p, r) for p, group in zip(work, attempts) for r in group]


def tokenizer(target, maximum, records, timeout):
    observations = []
    for _ in range(maximum + 2):
        probe = local("tokenizer", maximum=maximum, observations=observations)
        probe.update(raw=True, kind="tokenizer", timeout=timeout)
        row = ask(target, probe)
        records.append((probe, row))
        tokens = row.get("metrics", {}).get("input_tokens")
        if not tokens or row.get("text", "").strip().upper() not in ("OK", "OK."):
            row.setdefault("error", "缺输入 token 或响应异常")
            break
        observations.append(dict(probe=probe["probe"], tokens=tokens))
        if len(observations) > 1 and probe["probe"] is None:
            return tokenizer_result(observations, target.slug)
    return dict(observations=observations, status="数据不足")


def tokenizer_result(observations, model):
    if (
        not 3 <= len(observations) <= 62
        or observations[0]["probe"] is not None
        or observations[-1]["probe"] is not None
        or any(
            type(o["tokens"]) is not int or not 0 < o["tokens"] < 10**8
            for o in observations
        )
        or any(not isinstance(o["probe"], str) for o in observations[1:-1])
    ):
        raise ValueError("分词器观测不完整")
    clean = [dict(tokens=o["tokens"], probe=o["probe"]) for o in observations]
    result = checked("tokenizer", observations=clean, model=model, finish=True)
    drift = clean[0]["tokens"] != clean[-1]["tokens"]
    return dict(
        observations=clean,
        status="基线漂移，仅供参考" if drift else "基线一致",
        **result,
    )


def evaluate(target, version, args, probes, bank, round_id):
    records = execute(target, probes, args)
    summary = {}
    if args.tokenizer:
        summary["tokenizer"] = tokenizer(target, args.tokenizer, records, args.timeout)
    failures = []
    samples = []
    answers = {}
    canary = []
    for i, (p, row) in enumerate(records, 1):
        kind = p["kind"]
        if "error" in row:
            failures.append(f"{i} {kind} {row['error']}")
            continue
        if kind == "numbers":
            samples.append(dict(expected=row["expected"], values=row["values"]))
        if kind == "iq":
            summary["iq"] = checked(
                "grade",
                text="ANSWERS\n" + "\n".join(row["answers"]),
                seed=args.seed,
                level=args.level,
                model=target.slug,
            )
            summary["iq"]["reasoning"] = row.get("metrics", {}).get("reasoning")
        if kind == "context":
            summary["context"] = dict(
                tokens=p["approxTokens"],
                input_tokens=row.get("metrics", {}).get("input_tokens"),
                found={k: v in row["text"] for k, v in p["codes"].items()},
            )
        if kind == "long":
            summary["long_output"] = checked("long", text=row["text"])
            summary["long_output"]["exact"] = row["text"].split() == [
                str(i) for i in range(1, 1501)
            ]
        if kind == "identity":
            answers[p["id"]] = row["text"]
        if kind == "canary":
            canary.append(row["text"] == p["expected"])
    individual = {
        p["id"]: row
        for p, row in records
        if p["kind"] == "individual" and "text" in row
    }
    if individual and len(individual) == sum(p["kind"] == "individual" for p in probes):
        iq = checked(
            "individual",
            texts=[r["text"] for r in individual.values()],
            seed=args.seed,
            level=args.level,
            model=target.slug,
        )
        iq["tokens"] = {
            key: [r["metrics"].get("reasoning"), r["metrics"].get("out")]
            for key, r in individual.items()
        }
        summary["iq"] = iq
    if canary:
        summary["canary"] = canary
    if answers and len(answers) == sum(p["kind"] == "identity" for p in probes):
        summary["identity"] = checked(
            "identity", level=args.identity, answers=answers, model=target.slug
        )
    if samples:
        summary["fp"] = checked("score", samples=samples, strict=args.strict, bank=bank)
        if args.redraw and summary["fp"]["decision"] == "not_model":
            extra = execute(target, probes[: args.count], args)
            samples = []
            for i, (p, row) in enumerate(extra, len(records) + 1):
                if "error" in row:
                    failures.append(f"{i} numbers {row['error']}")
                else:
                    samples.append(dict(expected=row["expected"], values=row["values"]))
            records.extend(extra)
            summary["discarded_fp"] = summary["fp"]
            if samples:
                summary["fp"] = checked(
                    "score", samples=samples, strict=args.strict, bank=bank
                )
    summary["numbers"] = [[r["expected"], len(r["values"])] for r in samples]
    if args.save_numbers and samples:
        summary["samples"] = samples
    metrics = [r.get("metrics", {"state": "无日志"}) for p, r in records]
    config = dict(
        client=target.client,
        version=version,
        route=target.route,
        model=target.slug or None,
        channel=target.channel or None,
        effort=target.effort or None,
        observed=sorted({m for _, r in records for m in r.get("models", [])}),
        served=sorted({m["served"] for m in metrics if m.get("served")}),
        seed=args.seed,
        level=args.level,
        lang=args.lang,
        dependencies=verify(),
        protocol=2,
        probes=[p["kind"] for p in probes],
        context=args.context,
        identity=args.identity,
        image=args.image,
        redraw=args.redraw,
        tokenizer=args.tokenizer,
        strict=args.strict,
        parallel=args.parallel,
        timeout=args.timeout,
        bank=digest(bank["shared_detector.bin"]) if bank else None,
    )
    if args.fixed:
        config["fixed"] = args.fixed
    return dict(
        **summary,
        schema=3,
        config=config,
        metrics=metrics,
        attempts=len(records),
        round=round_id,
        valid=len(records) - len(failures),
        excluded=failures,
        replayed=bool(
            summary.get("iq")
            or summary.get("fp")
            or summary.get("identity")
            or summary.get("long_output")
            or summary.get("tokenizer", {}).get("verdict")
        ),
        sample_sha256=digest(
            json.dumps([r for _, r in records], sort_keys=True).encode()
        ),
    )


def effort_comparison(high, low):
    def values(rows, field):
        return [r["iq"][field] for r in rows if r.get("iq", {}).get(field) is not None]

    result = {}
    for field in ("correct", "reasoning"):
        a, b = values(high, field), values(low, field)
        if len(a) == len(b) == len(high):
            result[field] = [statistics.median(a), statistics.median(b)]
    pairs = []
    for a, b in zip(high, low):
        for key, values in a.get("iq", {}).get("tokens", {}).items():
            other = b.get("iq", {}).get("tokens", {}).get(key, [None])[0]
            if "-L3" in key and values[0] is not None and other is not None:
                pairs.append((values[0], other))
    if pairs:
        result["hard_pairs"] = len(pairs)
        result["hard_reasoning"] = [statistics.median(column) for column in zip(*pairs)]
    return result
