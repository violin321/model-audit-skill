"""Join only new, unique Magpie records to the ephemeral Codex thread."""

import datetime as dt
import json
import os
import re
import time
from pathlib import Path

from catalog import ID

BASE = Path.home() / ".config/magpie"
USAGE = BASE / "usage.jsonl"
FIELDS = set(
    "agent session native_session route_id t req effort served status in out reasoning ttft_ms ms "
    "time id model tries".split()
)


def project(obj):
    return {k: v for k, v in obj.items() if k in FIELDS}


def snapshot():
    now = dt.datetime.now().astimezone()
    routing = BASE / "routing" / f"{now.date()}.jsonl"
    cursors = {}
    for path in (USAGE, routing):
        try:
            stat = path.lstat()
            cursors[path] = (stat.st_ino, stat.st_size)
        except OSError:
            cursors[path] = (None, 0)
    return now, cursors


def appended(path, cursor, thread):
    inode, offset = cursor
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        stat = os.fstat(stream.fileno())
        if (
            not inode
            or inode != stat.st_ino
            or not 0 <= stat.st_size - offset <= 4_000_000
        ):
            raise ValueError
        stream.seek(offset)
        for line in stream.read(stat.st_size - offset).splitlines():
            if thread.encode() not in line:
                continue
            record = json.loads(line, object_hook=project)
            if thread in (record.get("session"), record.get("native_session")):
                yield record


def count(value):
    if type(value) is int and 0 <= value < 10**9:
        return value


def identify(rows, thread, target, start, end):
    if len(rows) != 1:
        return {"state": "多条同会话记录" if rows else "缺少会话记录"}
    row = rows[0]
    if (
        row.get("agent") != "codex"
        or row.get("native_session", thread) != thread
        or row.get("session", thread) != thread
        or not start <= dt.datetime.fromisoformat(row["t"]) <= end
    ):
        return {"state": "会话或时间冲突"}
    if row.get("req") != target.slug or row.get("effort") != target.effort:
        return {"state": "请求模型或档位未核实"}
    served = row.get("served")
    if not isinstance(served, str) or len(served) > 128 or not ID.fullmatch(served):
        served = None
    metrics = {
        "state": "已关联",
        "served": served,
        "status": count(row.get("status")),
        "ttft_ms": count(row.get("ttft_ms")),
        "out": count(row.get("out")),
        "input_tokens": count(row.get("in")),
        "ms": count(row.get("ms")),
        "reasoning": count(row.get("reasoning")),
    }
    return metrics


def fallback(routes, usage, thread):
    if len(routes) != 1 or not usage.get("route_id"):
        return None
    route = routes[0]
    if (
        route.get("id") != usage["route_id"]
        or route.get("session") != thread
        or route.get("time") != usage["t"]
        or route.get("agent") != "codex"
        or route.get("model") != usage["req"]
        or route.get("effort") != usage["effort"]
        or route.get("status") != usage.get("status")
        or route.get("served") != usage.get("served")
    ):
        return None
    tries = route.get("tries")
    if not isinstance(tries, list) or not tries:
        return None
    if len(tries) == 1:
        return "单次尝试"
    if all(t.get("id") and t.get("model") for t in tries):
        if len({(t["id"], t["model"]) for t in tries}) > 1:
            return "切换线路或模型"
        return "同线路重试"
    return None


def collect(cursor, lines, target):
    start, cursors = cursor
    end = dt.datetime.now().astimezone()
    try:
        events = [json.loads(line) for line in lines.splitlines() if line.strip()]
        threads = [
            e.get("thread_id") for e in events if e.get("type") == "thread.started"
        ]
        if len(threads) != 1 or not re.fullmatch(
            r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", threads[0]
        ):
            return {"state": "缺少唯一会话"}
        thread = threads[0]
        for delay in (0, 0.25, 0.75):
            time.sleep(delay)
            rows = list(appended(USAGE, cursors[USAGE], thread))
            if rows:
                break
        metrics = identify(rows, thread, target, start, end)
        if metrics["state"] == "已关联":
            routing = next(path for path in cursors if path != USAGE)
            try:
                routes = list(appended(routing, cursors[routing], thread))
                metrics["fallback"] = fallback(routes, rows[0], thread)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                metrics["fallback"] = None
        return metrics
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"state": "日志或事件格式异常"}
