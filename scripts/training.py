"""A collection has one immutable client configuration and 36 checkpointed challenges."""

import base64
import json
import tempfile
from pathlib import Path

from audit import SDK, ask, digest, local, offline, verify
from storage import location, locked, name, read, write


def prompt_for(q):
    return "\n".join(filter(None, [q["system"], q["user_prefix"], q["prompt"]]))


def fixed(indices, count):
    suite = local("suite")
    if len(set(indices)) != count or len(indices) != count or any(
        not 1 <= i <= len(suite) for i in indices
    ):
        raise ValueError("固定挑战需选 1..36 中不同编号，数量与 --count 一致")
    return [
        dict(id=q["challenge_id"], expected_count=q["expected_count"], prompt=prompt_for(q))
        for q in (suite[i - 1] for i in indices)
    ]


def collect(args, target, version):
    suite = local("suite")
    if len(suite) != 36:
        raise ValueError("采样题库异常")
    config = dict(
        client=target.client, route=target.route, version=version, dependencies=verify()
    )
    if args.plan:
        from audit import STORE

        path = STORE / "collections" / (name(args.name) + ".json")
        state = read(path) if path.exists() else None
        if state and (not args.resume or state["config"] != config):
            raise ValueError("同名任务需 --resume 且配置、版本一致")
        if not state and args.resume:
            raise ValueError("没有可续采的批次")
        done = len(state["records"]) if state else 0
        print(target.route, "本次最多", min(args.limit, len(suite) - done), "次，已完成", done)
        return
    path = location("collections", args.name)
    with locked(path):
        if args.resume and not path.exists():
            raise ValueError("没有可续采的批次")
        state = (
            read(path)
            if path.exists()
            else dict(config=config, records={}, failures={})
        )
        if state["config"] != config or (path.exists() and not args.resume):
            raise ValueError("同名任务需 --resume 且配置、版本一致")
        records = state["records"]
        pending = [q for q in suite if q["challenge_id"] not in records][: args.limit]
        print(target.route, "本次最多", len(pending), "次，已完成", len(records))
        for q in pending:
            key = q["challenge_id"]
            row = ask(target, dict(
                prompt=prompt_for(q), expected_count=q["expected_count"], timeout=args.timeout
            ))
            metrics = row.get("metrics", {})
            if "error" in row:
                state["failures"][key] = row["error"]
            elif target.client == "codex" and (
                not metrics.get("served") or metrics.get("fallback") != "单次尝试"
            ):
                state["failures"][key] = "路由证据不足"
            else:
                models = row.get("models", [])
                observed = metrics.get("served") or (models[0] if len(models) == 1 else None)
                if not observed or state.setdefault("observed", observed) != observed:
                    raise ValueError("模型未知或发生变化，停止续采")
                records[key] = row["values"][:500]
                if len(row["values"]) > 500:
                    state.setdefault("truncated", {})[key] = True
                state["failures"].pop(key, None)
            write(path, state)
            print(key, state["failures"].get(key, "已保存"), flush=True)
        if len(records) != len(suite):
            print("尚未完成", len(suite) - len(records))
            return 1


def batch(key, label):
    data = read(location("collections", key))
    if data["config"]["dependencies"] != verify() or not data.get("observed"):
        raise ValueError("采样来源或版本未知")
    samples = []
    for q in local("suite"):
        cid = q["challenge_id"]
        values = data["records"].get(cid, [])
        expected = q["expected_count"]
        if not (
            max(80, (expected * 55 + 99) // 100) <= len(values) <= 500
            and all(type(n) is int and 1 <= n <= 355 for n in values)
        ):
            raise ValueError("采样未完成或异常 " + cid)
        samples.append(
            dict(
                id=key + "-" + cid,
                challenge_id=cid,
                condition=q["condition"],
                text=",".join(map(str, values)),
                expected_count=expected,
                prompt=q["prompt"],
                system_prompt="",
                completion="truncated" if data.get("truncated", {}).get(cid) else "complete",
                actual_channel=None,
                note=None,
                attempt=None,
            )
        )
    return dict(
        schema_version=1,
        purpose="reference",
        id=key,
        model=dict(id=name(label), family="local", family_name="本机"),
        source=dict(channel=data["config"]["client"] + "-subscription", endpoint=None),
        request=dict(format=None, response_models=[data["observed"]]),
        plan=dict(challenge_ids=[s["challenge_id"] for s in samples]),
        samples=samples,
        provenance=data["config"],
    )


def enroll(args):
    incoming = batch(args.collection, args.label)
    path = location("references", args.label)
    with locked(path):
        if path.exists() and read(path) != incoming:
            raise ValueError("标签已占用，请另选标签")
        if not args.dry_run:
            write(path, incoming)
    print(
        "预检通过" if args.dry_run else "已入本机参考库",
        args.label,
        len(incoming["samples"]),
    )


def retrain(args):
    path = location("banks", args.name)
    with locked(path):
        batches = [read(location("references", label)) for label in args.labels]
        if len({b["id"] for b in batches}) != len(batches) or len(batches) < 2:
            raise ValueError("至少需要两组不同的独立采样")
        for label, b in zip(args.labels, batches):
            if b != batch(b["id"], label):
                raise ValueError("参考数据已变动")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            result = json.loads(
                offline(root, [SDK], {"op": "train", "batches": batches})
            )
            print(json.dumps(result, ensure_ascii=False))
            if result.get("rejected"):
                raise ValueError("留出校准未通过，放弃发布")
            files = {
                key: (root / key).read_bytes()
                for key in ("unified_bank.json", "shared_detector.bin")
            }
            payload = {
                key: base64.b64encode(value).decode() for key, value in files.items()
            }
            write(
                path,
                dict(
                    files=payload,
                    hashes={k: digest(v) for k, v in files.items()},
                    result=result,
                ),
            )


def bank(key):
    if not key:
        return None
    data = read(location("banks", key))
    files = {}
    for filename in ("unified_bank.json", "shared_detector.bin"):
        value = base64.b64decode(data["files"][filename], validate=True)
        if digest(value) != data["hashes"][filename]:
            raise ValueError("私库校验异常")
        files[filename] = value
    return files
