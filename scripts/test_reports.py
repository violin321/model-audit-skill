"""Offline CLI regression. Run with python3 -B scripts/test_reports.py."""

import base64
import hashlib
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

CLI = Path(__file__).resolve().with_name("run.py")
ROW = {
    "round": 1,
    "config": {
        "client": "agy", "route": "brio-3.2", "model": "brio-3.2",
        "level": "quick", "seed": 42, "version": "offline",
    },
    "valid": 4,
    "attempts": 4,
    "excluded": [],
    "iq": {"correct": 9, "total": 12, "score": 75},
    "fp": {
        "decision": "scored",
        "used_outputs": 3,
        "prediction": "lumo-2.0",
        "probability": 0.65,
        "results": [
            {"model": "lumo-2.0", "family": "lumo", "probability": 0.65},
            {"model": "lumo-2.1", "family": "lumo", "probability": 0.20},
            {"model": "brio-3.2", "family": "brio", "probability": 0.10},
            {"model": "lumo-1.0", "family": "lumo", "probability": 0.05},
        ],
    },
}
COMPACT = "agy brio-3.2 quick seed 42 有效 4/4 答对 9/12 served 未知 lumo-2.0 65.00%"


class ReportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        # The store and history defaults bind at import time.
        self.enterContext(patch.dict(os.environ, HOME=temporary.name))
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("external process")))
        self.enterContext(patch("subprocess.check_output", return_value="offline"))
        self.enterContext(patch("shutil.which", return_value="agy"))
        self.enterContext(patch("catalog.agy_models", return_value=["brio-3.2"]))
        self.enterContext(patch("probes.local", return_value={"prompt": "offline"}))
        self.evaluation = deepcopy(ROW)
        self.enterContext(patch("probes.evaluate", return_value=self.evaluation))
        import report

        self.assertEqual(report.STORE, self.home / ".local/share/model-audit")

    def cli(self, *args, code=0):
        output = io.StringIO()
        with patch.object(sys, "argv", [str(CLI), *args]), redirect_stdout(output):
            with self.assertRaises(SystemExit) as exit_status:
                runpy.run_path(str(CLI), run_name="__main__")
        self.assertEqual(exit_status.exception.code, code)
        return output.getvalue()

    def run_report(self, *flags, code=0):
        output = self.cli("run", "--client", "agy", "--model", "brio-3.2",
                          "--seed", "42", *flags, code=code)
        summary, path = output.splitlines()[-2:]
        self.assertEqual(summary, COMPACT)
        self.assertEqual(Path(path).name, "report.md")
        directory = Path(path).parent
        self.assertEqual(directory.parent, self.home / ".local/share/model-audit")
        self.assertEqual(json.loads((directory / "summary.json").read_text()), [ROW])
        return directory

    def test_default_and_history(self):
        with patch.dict(sys.modules, report_html=None):
            directory = self.run_report()
        self.assertEqual({p.name for p in directory.iterdir()}, {"report.md", "summary.json"})
        markdown = (directory / "report.md").read_text()
        self.assertIn(COMPACT, markdown)
        self.assertIn("数字指纹 Top 3", markdown)
        self.assertIn("1. lumo-2.0 65.00% · 2. lumo-2.1 20.00% · 3. brio-3.2 10.00%", markdown)
        self.assertIn("lumo 家族合计 90.00%", markdown)
        self.assertIn("指纹偏离请求模型，建议换随机题复测", markdown)
        history = self.cli("history", "--html")
        self.assertTrue(history.startswith("<!doctype html>"))
        self.assertIn(f"{directory.name} {COMPACT}", history)

    def test_html(self):
        directory = self.run_report("--html")
        self.assertEqual({p.name for p in directory.iterdir()},
                         {"report.md", "summary.json", "report.html"})
        page = (directory / "report.html").read_text()
        css = page.split("<style>", 1)[1].split("</style>", 1)[0]
        digest = base64.b64encode(hashlib.sha256(css.encode()).digest()).decode()
        self.assertIn(
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            f"base-uri 'none'; form-action 'none'; style-src 'sha256-{digest}'\">",
            page,
        )
        self.assertNotIn("unsafe-inline", page)
        self.assertIn("数字指纹 · Top 3", page)
        for model in ("lumo-2.0", "lumo-2.1", "brio-3.2"):
            self.assertIn(f'<div class="bar"><span>{model}</span>', page)
        self.assertNotIn("lumo-1.0", page)
        self.assertIn("lumo 家族合计 90.00%", page)
        self.assertIn("指纹偏离请求模型，建议换随机题复测", page)
        self.assertIn("历史对照", page)

    def test_threshold_and_report_parity(self):
        default = self.run_report("--min-score", "76", code=2)
        html = self.run_report("--html", "--min-score", "76", code=2)
        self.assertFalse((default / "report.html").exists())
        self.assertTrue((html / "report.html").is_file())
        # Only the timestamp in the heading may change between runs.
        self.assertEqual((default / "report.md").read_text().splitlines()[1:],
                         (html / "report.md").read_text().splitlines()[1:])
        self.assertEqual((default / "summary.json").read_bytes(),
                         (html / "summary.json").read_bytes())

    def test_explicit_exports(self):
        samples = [{"expected": 3, "values": [1, 2, 3]}]
        self.evaluation["samples"] = samples
        with patch("picture.picture") as picture:
            directory = self.run_report("--save-numbers", "--png")
        picture.assert_called_once_with(COMPACT, directory / "report-1.png")
        numbers = json.loads((directory / "numbers.json").read_text())
        self.assertEqual(numbers["rounds"][0]["samples"], samples)
        self.assertFalse((directory / "report.html").exists())


if __name__ == "__main__":
    unittest.main()
