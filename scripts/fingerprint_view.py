"""Presentation only. Keep detector order, including distinct dated snapshots."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

WARNING = "指纹偏离请求模型，建议换随机题复测"
FIXED = "固定题区分度可能偏弱"
NEAR = "同系波动，可结合 Top 3 或多轮复测"
UNKNOWN = "比对未知"
MATCH = "匹配一致"
EFFORT = {"low", "medium", "high", "xhigh", "max", "ultra", "free"}


def label(value):
    return value.strip() if isinstance(value, str) else ""


def snapshot(token):
    if not re.fullmatch(r"[0-9]{4}", token):
        return False
    try:
        date(2000, int(token[:2]), int(token[2:]))
        return True
    except ValueError:
        return False


def canonical(value):
    name = label(value).lower()
    # In the reference bank "max" also names a Qwen variant.
    while "-" in name and name not in ("qwen4-max", "qwen3.8-max"):
        base, _, suffix = name.rpartition("-")
        if suffix not in EFFORT and not snapshot(suffix):
            break
        name = base
    # Only exact aliases. The identity probe's broad regexes merge distinct models.
    if name in ("gpt-6-astra/6.1-sol", "gpt-6.1-sol"):
        return "gpt-6-astra"
    if name == "deepseek-flash":
        return "deepseek-v4.1-flash"
    return re.sub(r"^(claude-(?:opus|sonnet|haiku|fable)-\d+)-(\d+)$", r"\1.\2", name)


@lru_cache(maxsize=1)
def reference():
    path = Path(__file__).with_name("vendor") / "data/unified_bank.json"
    models = json.loads(path.read_text(encoding="utf-8"))["models"]
    return {canonical(m["id"]): m["family"] for m in models}


def adjacent(left, right):
    # Keep the whole product line, including variant and major version.
    # The bank lists 6.1 Sol under the shared 6 Astra entry.
    if {left, right} == {"gpt-6-astra", "gpt-6.2-sol"}:
        return True
    pattern = r"([a-z-]+[0-9]{1,3})(?:\.([0-9]{1,3}))?(-[a-z-]+)?"
    a, b = re.fullmatch(pattern, left), re.fullmatch(pattern, right)
    return bool(
        a and b and a[1] == b[1] and a[3] == b[3]
        and abs(int(a[2] or 0) - int(b[2] or 0)) == 1
    )


def probability(value):
    if type(value) in (float, int) and 0 <= value <= 1:
        return value


def probabilities_available(fp):
    return fp.get("decision") in (None, "scored") and fp.get(
        "probability_status", "reference_calibrated"
    ) == "reference_calibrated"


def percentage(value):
    return f"{value:.2%}" if value is not None else "概率不可用"


@dataclass(frozen=True)
class Candidate:
    name: str
    family: str
    probability: float | None


@dataclass(frozen=True)
class Fingerprint:
    top: list[Candidate]
    totals: list[str]
    note: str
    verdict: str = UNKNOWN
    fixed: bool = False


def family_totals(candidates):
    totals = []
    mass = {}
    for family in dict.fromkeys(c.family for c in candidates[:3] if c.family):
        members = [c for c in candidates if c.family == family]
        values = [c.probability for c in members if c.probability is not None]
        total = math.fsum(values)
        if values and total <= 1 + 1e-9:
            mass[family] = min(total, 1)
        if len(members) > 1:
            scope = f"本轮返回的同族候选中 {len(values)}/{len(members)} 项有概率"
            totals.append(f"{family} 家族合计 {percentage(mass.get(family))}（{scope}）")
    return totals, mass


def compare_leader(cfg, prediction, candidates, families, mass):
    requested = canonical(label(cfg.get("model")).rsplit("/", 1)[-1])
    first = candidates[0]
    leader = canonical(first.name)
    if (
        cfg.get("bank") or requested not in families or not first.family
        or not first.probability or (prediction and canonical(prediction) != leader)
        or math.fsum(c.probability or 0 for c in candidates) > 1 + 1e-9
    ):
        return UNKNOWN
    if requested == leader:
        return MATCH
    if (
        families[requested] == first.family and adjacent(requested, leader)
        and mass.get(first.family, 0) >= 0.8
    ):
        return NEAR
    return WARNING


def fingerprint(row):
    cfg = row.get("config") or {}
    fp = row.get("fp") or {}
    decision = fp.get("decision")
    if decision == "not_model":
        return Fingerprint([], [], "数列分布异常，无法排名。")
    if decision == "unscorable":
        return Fingerprint([], [], "样本不足，无法评分。")

    prediction = label(fp.get("prediction")) or label(fp.get("prediction_name"))
    results = fp.get("results")
    if not isinstance(results, list) or not results:
        if not prediction:
            return Fingerprint([], [], "暂无候选")
        results = [dict(model=prediction, family=fp.get("family_prediction"),
                        probability=fp.get("probability"))]
    available = probabilities_available(fp)
    families = {} if cfg.get("bank") else reference().copy()
    candidates = []
    for item in results:
        if not isinstance(item, dict):
            item = {}
        name = label(item.get("model")) or label(item.get("display_name"))
        key = canonical(name)
        family = label(item.get("family")) or label(item.get("family_name"))
        if (re.fullmatch(r"[a-z0-9][a-z0-9._-]*", key)
                and key not in ("unknown", "none", "null", "default", "auto")
                and family.lower() not in ("", "local", "unknown", "未知")):
            families.setdefault(key, family.lower())
        value = item.get("probability")
        if not candidates and "probability" not in item and key == canonical(prediction):
            value = fp.get("probability")
        prob = probability(value) if available and name else None
        candidates.append(Candidate(name, families.get(key, ""), prob))

    if not any(c.name for c in candidates):
        return Fingerprint([], [], "暂无候选")
    first = candidates[0]
    note = ""
    if decision == "partial":
        note = "部分样本，仅供排名。"
    elif first.probability is not None and first.probability < 0.5:
        note = "首位候选概率低于 50%，置信度低。"

    totals, mass = family_totals(candidates)
    verdict = compare_leader(cfg, prediction, candidates, families, mass)
    return Fingerprint(candidates[:3], totals, note, verdict, bool(cfg.get("fixed")))
