import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.adapters import CodexAdapter, MockAdapter, Settings, OPTIONS
from harness.doctor import diagnose
from harness.scratch import demo_directory


class Adapters(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())) / "中文 home"
        self.root.mkdir()
        self.settings = Settings(self.root, "test-model", True)
        self.enterContext(patch("harness.adapters.shutil.which", return_value="tool path/codex"))
        self.enterContext(patch("harness.adapters.tempfile.TemporaryDirectory",
                                side_effect=demo_directory))
        self.process = self.enterContext(patch("subprocess.run"))

    def test_generation(self):
        original = os.environ.get("CODEX_HOME")

        def execute(cmd, **kwargs):
            self.assertEqual(kwargs["env"]["CODEX_HOME"], str(self.root))
            self.assertNotIn("--ignore-user-config", cmd)
            self.assertIn("test-model", cmd)
            self.assertEqual(kwargs["input"], b"prompt")
            (Path(kwargs["cwd"]) / cmd[cmd.index("--output-last-message") + 1]).write_text("```python\npass\n```")
            events = [dict(type="turn.completed", usage=dict(input_tokens=i, key="secret"))
                      for i in (2, 3)]
            return subprocess.CompletedProcess(cmd, 0, "\n".join(map(json.dumps, events)).encode())

        self.process.side_effect = execute
        self.assertEqual(CodexAdapter(self.settings).generate("prompt", 10),
                         ("pass", {"input_tokens": 5}))
        self.assertEqual(os.environ.get("CODEX_HOME"), original)

    def test_errors(self):
        adapter = CodexAdapter(Settings())
        for failure in (subprocess.TimeoutExpired("secret", 1),
                        subprocess.CalledProcessError(1, "secret", stderr=b"secret"), None):
            with self.subTest(failure=failure):
                self.process.side_effect = failure
                self.process.return_value = subprocess.CompletedProcess([], 0, b"")
                with self.assertRaises(ValueError) as error:
                    adapter.generate("secret", 1)
                self.assertNotIn("secret", str(error.exception))
                self.assertIn("--ignore-user-config", self.process.call_args.args[0])

    def test_config(self):
        with self.assertRaises(ValueError):
            Settings(use_user_config=True)
        with self.assertRaises(ValueError):
            Settings(model="x&echo")
        self.assertEqual(MockAdapter(["pass"]).generate("", 1), ("pass", None))

    def test_doctor(self):
        with patch("shutil.which", return_value=None):
            self.assertFalse(all(diagnose(self.settings).values()))
            self.process.assert_not_called()
        for options, expected in [("--json-extra", False), (" ".join(OPTIONS), True)]:
            self.process.return_value = subprocess.CompletedProcess([], 0, options.encode())
            report = diagnose(self.settings)
            self.assertEqual(all(report.values()), expected, report)
            self.assertNotIn("secret", str(report))
        for call in self.process.call_args_list:
            self.assertTrue("--help" in call.args[0] or "--version" in call.args[0]
                            or "inspect" in call.args[0])

    def test_failed_turn_never_retries_or_records_diagnostics(self):
        from types import SimpleNamespace
        from harness.__main__ import EXAMPLE, run

        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        self.process.return_value = subprocess.CompletedProcess(
            [], 0, b'{"type":"turn.failed","message":"secret"}', b"secret")
        args = SimpleNamespace(action="codex", settings=self.settings, case=EXAMPLE,
                               repairs=3, timeout=10)
        with patch("harness.__main__.check") as check:
            self.assertEqual(run(args), 1)
            check.assert_not_called()
        self.process.assert_called_once()
        raw = next(Path("runs").glob("*/report.json")).read_text(encoding="utf-8")
        self.assertNotIn("secret", raw)
        self.assertEqual(json.loads(raw)["status"], "ERROR")

    def test_empty_fence_and_invalid_events(self):
        def execute(cmd, **kwargs):
            (Path(kwargs["cwd"]) / "answer.txt").write_text("```python\n\n```")
            return subprocess.CompletedProcess(cmd, 0, events)

        self.process.side_effect = execute
        for events in (b"", b"not-json", b"[]"):
            with self.subTest(events=events), self.assertRaises(ValueError):
                CodexAdapter(Settings()).generate("prompt", 1)

    def test_doctor_timeout(self):
        self.process.side_effect = subprocess.TimeoutExpired("secret", 10)
        report = diagnose(self.settings)
        self.assertFalse(report["codex"])
        self.assertFalse(report["git"])
        self.assertNotIn("secret", str(report))
