import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from catalog import client_path
from metrics import collect, snapshot

ROOT = Path(__file__).resolve().parent
HOME_DIR = Path.home()
STORE = HOME_DIR / ".local/share/model-audit"
NODE = shutil.which("node", path="/opt/homebrew/bin:/usr/local/bin")
SDK = ROOT / "offline.mjs"
CLIENT_ENV = {
    "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
    "LANG": "en_US.UTF-8",
    "HOME": str(HOME_DIR),
    "TERM": "dumb",
    "NO_COLOR": "1",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify():
    lock = json.loads((ROOT / "lock.json").read_text())
    for name, sha in lock["files"].items():
        path = ROOT / "vendor" / name
        if path.is_symlink() or digest(path.read_bytes()) != sha:
            raise ValueError("本地依赖校验失败")
    return digest((ROOT / "lock.json").read_bytes())


def offline(directory, args, data=None):
    if not NODE:
        raise ValueError("请将 Node.js 安装在 /opt/homebrew/bin 或 /usr/local/bin")
    if not Path("/usr/bin/sandbox-exec").is_file():
        raise ValueError("离线计算需要 macOS 的 /usr/bin/sandbox-exec")
    profile = (
        "(version 1)(allow default)(deny network*)"
        f'(deny file-read-data (require-all (subpath "{HOME_DIR}") (require-not (subpath "{ROOT}"))))'
        f'(deny file-write* (require-not (subpath "{directory}")))'
    )
    cmd = ["/usr/bin/sandbox-exec", "-p", profile, NODE, *args]
    result = subprocess.run(
        cmd,
        cwd=directory,
        env={"LANG": "en_US.UTF-8", "TMPDIR": str(directory)},
        capture_output=True,
        input=json.dumps(data),
        text=True,
        timeout=1800 if data.get("op") == "train" else 45,
    )
    if result.returncode:
        raise RuntimeError("离线工具运行失败 " + Path(args[0]).name)
    return result.stdout


def local(op, **kwargs):
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp).resolve()
        bank = kwargs.pop("bank", None)
        if bank:
            for name, content in bank.items():
                (directory / name).write_bytes(content)
            kwargs["local"] = True
        return json.loads(offline(directory, [SDK], {"op": op, **kwargs}))


def prepare(seed):
    sheet = local("sheet", seed=seed, level="quick", lang="zh")
    return local("generate", count=3) + [sheet]


@lru_cache(maxsize=1)
def server_names(flags):
    # Only the name column of the client's redacted human-readable listing.
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [client_path("codex"), "mcp", "list", *flags],
            cwd=tmp,
            env=CLIENT_ENV,
            text=True,
            capture_output=True,
            check=True,
            timeout=30,
        )
    names = set()
    for line in result.stdout.splitlines():
        if not line.strip() or line.startswith(("Name ", "No MCP servers")):
            continue
        name = line.split()[0]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("客户端集成清单格式异常")
        names.add(name)
    return sorted(names)


def client_command(target, timeout=225):
    client = target.client
    binary = client_path(client)
    private = [
        ".agents",
        ".gemini/config/hooks.json",
        ".gemini/config/mcp_config.json",
        ".gemini/config/skills",
        ".gemini/config/rules",
        ".gemini/config/plugins",
        ".gemini/GEMINI.md",
        ".gemini/antigravity/skills",
        ".gemini/antigravity-cli/skills",
        ".codex/AGENTS.md",
        ".codex/memories",
        ".codex/skills",
        ".codex/hooks.json",
        ".codex/sessions",
        ".codex/history.jsonl",
        ".codex/plugins",
        ".orca",
        "Documents",
        "Desktop",
        ".local/share/model-audit",
    ]
    blocked = " ".join(f'(subpath "{HOME_DIR / path}")' for path in private)
    policy = f"(version 1)(allow default)(deny file-read* {blocked})"
    cmd = ["/usr/bin/sandbox-exec", "-p", policy, binary]
    if client == "agy":
        deny = [
            action + "(*)"
            for action in (
                "command",
                "read_file",
                "write_file",
                "read_url",
                "execute_url",
                "mcp",
            )
        ]
        settings = {
            "toolPermission": "strict",
            "agentMode": "",
            "allowNonWorkspaceAccess": False,
            "permissions": {"allow": [], "deny": deny},
        }
        return (
            cmd
            + target.flags()
            + [
                "--settings",
                json.dumps(settings),
                "--disable-slash-commands",
                "--log-file",
                "/dev/null",
                "--print-timeout",
                f"{timeout - 15}s",
                "--output-format",
                "stream-json",
                "-p",
            ]
        )
    cmd.extend(
        [
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-rules",
            "--json",
            "--sandbox",
            "read-only",
            *target.flags(),
        ]
    )
    for feature in [
        "hooks",
        "shell_tool",
        "shell_snapshot",
        "plugins",
        "apps",
        "memories",
        "multi_agent",
        "multi_agent_v2",
        "unified_exec",
        "sleep_tool",
    ]:
        cmd.extend(["--disable", feature])
    for setting in [
        "project_doc_max_bytes=0",
        "include_environment_context=false",
        "skills.include_instructions=false",
        'developer_instructions="Answer only the supplied question. No tools."',
        "notify=[]",
        'web_search="disabled"',
        "analytics.enabled=false",
        'approval_policy="never"',
        'history.persistence="none"',
        "mcp_servers={}",
        "tools.update_plan.enabled=false",
    ]:
        cmd.extend(["-c", setting])
    for server in server_names(tuple(cmd[cmd.index("--disable") :])):
        cmd.extend(["-c", f"mcp_servers.{server}.enabled=false"])
    return cmd


def parse(client, lines):
    messages = []
    models = set()
    complete = False
    for line in lines.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        for source in [
            event,
            event.get("init", {}),
            event.get("result", {}),
            event.get("usage", {}),
        ]:
            if isinstance(source, dict):
                value = source.get("model") or source.get("model_id")
                if isinstance(value, str) and re.fullmatch(
                    r"[A-Za-z0-9_./() +:-]{2,80}", value
                ):
                    models.add(value)
        if client == "codex":
            kind = event.get("type")
            if kind in ("item.started", "item.completed", "item.updated"):
                item = event["item"]
                if item["type"] == "error":
                    warning = item.get("message", "").lower()
                    if any(
                        key in warning
                        for key in ("tool", "command", "calling", "exec_command")
                    ):
                        raise ValueError("工具或未知步骤")
                    if any(
                        key in warning
                        for key in (
                            "not permitted",
                            "deprecated",
                            "unavailable",
                            "permission denied",
                            "skill",
                            "mcp",
                            "disabled",
                            "hook",
                        )
                    ):
                        continue
                if item["type"] not in ("agent_message", "reasoning"):
                    raise ValueError("工具或未知步骤")
                if item["type"] == "agent_message" and kind == "item.completed":
                    messages.append(item["text"])
            elif kind == "turn.completed":
                complete = True
            elif kind not in ("thread.started", "turn.started"):
                raise ValueError("异常事件")
        else:
            kind = event.get("event")
            if kind == "step_update":
                step = event["step_update"]
                if step.get("step_type") not in (
                    "agent_response",
                    "thinking",
                    "user_input",
                    "reasoning",
                ):
                    raise ValueError("工具或未知步骤")
            elif kind == "result":
                result = event["result"]
                complete = (
                    result["status"] == "SUCCESS" and result.get("num_turns", 1) == 1
                )
                messages.append(result.get("response", ""))
            elif kind != "init":
                raise ValueError("异常事件")
    if not complete or len(messages) != 1 or not messages[0].strip():
        raise ValueError("不完整回复")
    return messages[0].strip(), sorted(models)


def normalize(probe, text):
    if "expected_count" in probe:
        if text.startswith("[") and text.endswith("]"):
            text = text[1:-1]
        expected = probe["expected_count"]
        if not re.fullmatch(r"[0-9,，、;；\s]+", text):
            raise ValueError("非数字序列")
        values = [int(n) for n in re.findall("[0-9]+", text)]
        if probe.get("strict") and len(values) != expected:
            raise ValueError("严格模式数字数量不符")
        if len(values) < max(80, math.ceil(expected * 0.55)) or not all(
            1 <= n <= 355 for n in values
        ):
            raise ValueError("数字数量不足或越界")
        return {"values": values, "expected": expected}
    if probe.get("raw"):
        return {"text": text}
    answers = text.removeprefix("ANSWERS").strip().splitlines()
    if len(answers) != probe.get("count", 12):
        raise ValueError("题单不完整")
    for i, line in enumerate(answers, 1):
        if not re.fullmatch(
            str(i) + r"[:：]\s*[\[\]0-9A-Za-z一二三四五六日天星期周,，、 \-]{1,90}",
            line.strip(),
        ):
            raise ValueError("题单答案格式异常")
    return {"answers": answers}


def input_tokens(client, lines):
    for line in reversed(lines.splitlines()):
        if not line.strip():
            continue
        event = json.loads(line)
        if client == "codex" and event.get("type") == "turn.completed":
            usage = event.get("usage", {})
        elif client == "agy" and event.get("event") == "result":
            usage = event.get("result", {}).get("usage", {})
        else:
            continue
        value = usage.get("input_tokens") if isinstance(usage, dict) else None
        if type(value) is int and 0 < value < 10**8:
            return value


def ask(target, probe):
    client = target.client
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp).resolve() / "empty"
        cwd.mkdir()
        timeout = probe.get("timeout", 225)
        cmd = client_command(target, timeout)
        prompt = probe["prompt"]
        if probe.get("image"):
            from picture import picture

            image = Path(tmp) / "question.png"
            picture(prompt, image)
            cmd.extend(["--image", str(image)])
            prompt = "Answer the instruction shown in this image directly. No tools."
        if client == "codex":
            cmd.append("-")
        elif len(prompt.encode()) > 96000:
            cmd.extend(["--input-format", "stream-json"])
            prompt = (
                json.dumps(
                    {"type": "user", "message": {"role": "user", "content": prompt}}
                )
                + "\n"
            )
        else:
            cmd.append(prompt)
            prompt = ""
        cursor = snapshot() if client == "codex" else None
        try:
            result = subprocess.run(
                cmd,
                cwd=cwd,
                env={**CLIENT_ENV, "TMPDIR": tmp},
                input=prompt,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {"error": "超时"}
        metrics = (
            collect(cursor, result.stdout, target)
            if cursor
            else {"state": "agy 无本机路由日志"}
        )
        if result.returncode:
            reasons = [
                "permission denied",
                "operation not permitted",
                "invalid",
                "unknown",
                "authentication",
                "login",
                "unauthorized",
                "timeout",
                "rate limit",
                "quota",
                "429",
                "401",
                "403",
                "503",
                "sandbox",
            ]
            seen = [x for x in reasons if x in (result.stderr + result.stdout).lower()]
            return {
                "metrics": metrics,
                "error": "客户端退出 " + str(result.returncode) + " " + ",".join(seen),
            }
        try:
            text, models = parse(client, result.stdout)
            metrics["input_tokens"] = input_tokens(
                client, result.stdout
            ) or metrics.get("input_tokens")
            if metrics["state"] == "请求模型或档位未核实":
                return {"metrics": metrics, "error": metrics["state"]}
            if metrics.get("status") and not 200 <= metrics["status"] < 300:
                return {"metrics": metrics, "error": "网关异常"}
            return {**normalize(probe, text), "models": models, "metrics": metrics}
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError
                and str(exc)
                in (
                    "工具或未知步骤",
                    "异常事件",
                    "不完整回复",
                    "非数字序列",
                    "严格模式数字数量不符",
                    "数字数量不足或越界",
                    "题单不完整",
                    "题单答案格式异常",
                )
                else "事件解码失败"
            )
            return {"metrics": metrics, "error": reason}
