import subprocess

from audit import ROOT


def picture(text, path):
    profile = "(version 1)(allow default)(deny network*)"
    subprocess.run(
        [
            "/usr/bin/sandbox-exec",
            "-p",
            profile,
            "/usr/bin/osascript",
            "-l",
            "JavaScript",
            ROOT / "picture.js",
            str(path),
            text,
        ],
        cwd=path.parent,
        env={"LANG": "en_US.UTF-8"},
        capture_output=True,
        check=True,
        timeout=20,
    )
    if not path.read_bytes().startswith(b"\x89PNG"):
        raise ValueError("图片生成失败")
