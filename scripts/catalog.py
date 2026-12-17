"""Only public client model IDs and effort declarations are used."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

CATALOG = Path.home() / ".codex/magpie-models.json"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*(?:/[A-Za-z0-9][A-Za-z0-9._+-]*)*")


@dataclass(frozen=True)
class Target:
    client: str
    slug: str = ""
    effort: str = ""

    @property
    def channel(self):
        return self.slug.rpartition("/")[0] if self.client == "codex" else ""

    @property
    def route(self):
        if self.client == "agy":
            return (self.slug or "客户端默认") + (
                " " + self.effort if self.effort else ""
            )
        return f"magpie/{self.slug} {self.effort}"

    def flags(self):
        if self.client == "agy":
            flags = ["--model", self.slug] if self.slug else []
            return flags + (["--effort", self.effort] if self.effort else [])
        return [
            "-m",
            self.slug,
            "-c",
            'model_provider="magpie"',
            "-c",
            f'model_reasoning_effort="{self.effort}"',
        ]


def catalog(path=CATALOG):
    try:
        if path.is_symlink():
            raise ValueError
        rows = json.loads(path.read_text())["models"]
        result = {}
        for row in rows:
            if (
                row.get("visibility") != "list"
                or row.get("supported_in_api") is not True
            ):
                continue
            slug = row["slug"]
            efforts = tuple(
                level["effort"] for level in row["supported_reasoning_levels"]
            )
            if not ID.fullmatch(slug) or slug in result or "/" not in slug:
                raise ValueError
            if any(not re.fullmatch("[a-z]+", level) for level in efforts):
                raise ValueError
            result[slug] = efforts
        if not result:
            raise ValueError
        return result
    except (AttributeError, OSError, KeyError, TypeError, ValueError):
        raise ValueError("本机 Magpie 模型目录缺失、重复或格式异常") from None


def client_path(client):
    paths = [str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
    binary = shutil.which(client, path=os.pathsep.join(paths))
    if not binary:
        raise ValueError(f"未找到 {client}，请核对 README 中的安装位置")
    return binary


def agy_models(env):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            proc = subprocess.run(
                [client_path("agy"), "models"],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=35,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("agy models 获取失败") from None
    ids = [line.split("\t")[0] for line in proc.stdout.splitlines() if "\t" in line]
    if (
        not ids
        or len(set(ids)) != len(ids)
        or not all(ID.fullmatch(key) for key in ids)
    ):
        raise ValueError("agy models 没有唯一的模型清单")
    return ids


def select(models, model=None, channel=None, effort=None):
    if channel == "":
        raise ValueError("渠道不能为空")
    if model is None:
        model = os.environ.get("MODEL_AUDIT_CODEX_MODEL")
    matches = [
        slug
        for slug in models
        if (model is None or model == slug or model == slug.rsplit("/", 1)[-1])
        and (channel is None or channel == slug.rpartition("/")[0])
    ]
    if not matches:
        raise ValueError("模型或渠道未匹配，请用 models 核对完整标识")
    if len(matches) != 1:
        raise ValueError("模型或渠道有歧义，请用 --model 指定完整标识 " + "、".join(matches))
    slug = matches[0]
    if effort is None:
        effort = os.environ.get("MODEL_AUDIT_CODEX_EFFORT")
    if effort is None and len(models[slug]) == 1:
        effort = models[slug][0]
    if effort not in models[slug]:
        raise ValueError(
            "请用 --effort 或 MODEL_AUDIT_CODEX_EFFORT 指定有效档位，目录可选 "
            + (", ".join(models[slug]) or "无，无法核实推理档位")
        )
    return Target("codex", slug, effort)


def targets(args, env):
    custom = any(
        x is not None for x in (args.model, args.channel, args.effort, args.against)
    )
    if args.client == "both" and custom:
        raise ValueError("自选参数需显式指定 --client codex 或 agy")
    if args.client == "agy":
        if args.channel is not None or args.against is not None:
            raise ValueError(
                "agy 使用当前默认或完整 --model ID，档位随 ID，渠道及 --against 仅用于 Codex"
            )
        if args.model is not None and args.model not in agy_models(env):
            raise ValueError("agy models 无此 ID")
        if args.effort is not None and args.effort not in (
            "none",
            "low",
            "medium",
            "high",
            "xhigh",
            "max",
        ):
            raise ValueError("agy 档位无效")
        return [Target("agy", args.model or "", args.effort or "")]
    models = catalog()
    result = [select(models, args.model, args.channel, args.effort)]
    if args.against is not None:
        other, separator, level = args.against.partition("@")
        result.append(
            select(models, other, None, level if separator else result[0].effort)
        )
        if result[0] == result[1]:
            raise ValueError("两个配置相同")
    if args.client == "both":
        result.append(Target("agy"))
    return result
