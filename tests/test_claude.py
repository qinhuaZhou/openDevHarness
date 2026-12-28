import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from harness.__main__ import EXAMPLE, run
from harness.adapters import Settings
from harness.claude import ClaudeAdapter, ClaudeSettings, FLAGS, parse_result
from harness.doctor import diagnose
from harness.project import import_solution
from harness.scratch import demo_directory
from harness.state import evaluate


class Claude(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.enterContext(patch.dict(os.environ, ANTHROPIC_API_KEY="test-private",
                                     OPENAI_API_KEY="other-private", SONAR_TOKEN="scan-private",
                                     GITLAB_TOKEN="git-private"))
        self.settings = ClaudeSettings("sonnet")
        self.adapter = ClaudeAdapter(self.settings)
        self.usage = dict(input_tokens=2, cache_creation_input_tokens=3, cache_read_input_tokens=5,
                          output_tokens=7)
        self.row = dict(type="result", subtype="success", is_error=False, usage=self.usage, result="pass")
        self.args = SimpleNamespace(action="claude", settings=self.settings, case=EXAMPLE,
                                    repairs=1, timeout=30, max_tokens=40)

    def test_command_environment(self):
        with patch("shutil.which", return_value="claude"), \
                patch("tempfile.TemporaryDirectory", side_effect=demo_directory), \
                patch("subprocess.run") as call:
            call.return_value.stdout = json.dumps(self.row).encode()
            source, usage = self.adapter.generate("中文", 3)
        self.assertEqual(source, "pass")
        self.assertEqual(usage["input_tokens"], 10)
        args = call.call_args.args[0]
        self.assertTrue(set(FLAGS) <= set(args))
        self.assertEqual(args[args.index("--tools")+1], "")
        self.assertIn("mcp__*", args)
        self.assertNotIn("中文", args)
        env = call.call_args.kwargs["env"]
        self.assertEqual(env["ANTHROPIC_API_KEY"], "test-private")
        self.assertNotIn("ANTHROPIC_API_KEY", Settings().environment())
        for name in ("OPENAI_API_KEY", "SONAR_TOKEN", "GITLAB_TOKEN", "CODEX_HOME"):
            self.assertNotIn(name, env)
        self.assertFalse(Path(env["CLAUDE_CONFIG_DIR"]).parent.exists())

    def test_denials_and_missing_usage(self):
        for change in (dict(type="other"), dict(is_error=True), dict(subtype="error"), dict(result=""),
                       dict(result=[]), dict(earlier_results=["answer"])):
            with self.assertRaises(ValueError):
                parse_result(json.dumps(dict(self.row, **change)))
        for usage in ({}, None, dict(self.usage, input_tokens=True), dict(self.usage, output_tokens=-1)):
            self.assertEqual(parse_result(json.dumps(dict(self.row, usage=usage))), ("pass", None))
        with self.assertRaises(ValueError):
            ClaudeSettings("--unsafe")

    def test_no_fallback_and_redaction(self):
        with patch("shutil.which", return_value=None):
            with self.assertRaisesRegex(ValueError, "not found"):
                self.adapter.generate("input", 1)
        with patch("shutil.which", return_value="claude"), \
                patch("tempfile.TemporaryDirectory", side_effect=demo_directory), \
                patch("subprocess.run", side_effect=subprocess.TimeoutExpired("test-private", 1)) as call:
            self.assertEqual(run(self.args), 1)
            self.assertEqual(call.call_count, 1)
        text = next(Path("runs").glob("*/report.json")).read_text()
        self.assertNotIn("test-private", text)
        self.assertEqual(json.loads(text)["stop_reason"], "generation_error")

    def test_repair_resume_and_import(self):
        with patch.object(ClaudeAdapter, "generate", return_value=parse_result(json.dumps(self.row))) as call, \
                patch("harness.__main__.check", side_effect=[("BLOCKED", "retry"), ("PASS", "")]) as check:
            self.assertEqual(run(self.args), 0)
            self.assertIn("retry", call.call_args.args[0])
            self.assertTrue(check.call_args.args[2])
            folder = next(Path("runs").iterdir())
            self.args.resume = folder
            self.assertEqual(run(self.args), 0)
            self.assertEqual(call.call_count, 2)
            self.args.settings = ClaudeSettings("another")
            with self.assertRaises(ValueError):
                run(self.args)
        report = json.loads((folder / "report.json").read_bytes())
        self.assertEqual(report["tokens"], 34)
        self.assertEqual(report["rounds"][0]["usage_source"], "result.usage")
        self.assertEqual(evaluate(Path("runs"))["claude"]["repaired"], 1)
        self.assertEqual(import_solution(folder)["agent"], "claude")

    def test_budget_includes_cache(self):
        self.args.max_tokens = 15
        with patch.object(ClaudeAdapter, "generate", return_value=parse_result(json.dumps(self.row))), \
                patch("harness.__main__.check") as check:
            self.assertEqual(run(self.args), 1)
            check.assert_not_called()
        report = json.loads(next(Path("runs").glob("*/report.json")).read_bytes())
        self.assertEqual(report["stop_reason"], "token_budget")

    def test_doctor(self):
        with patch("harness.doctor.probe", return_value=" ".join(FLAGS + ("--model",))) as probe:
            report = diagnose(self.settings)
            self.assertTrue(all(report.values()), report)
            self.assertNotIn("test-private", str(report))
            self.assertFalse(any(c.args[0] == "codex" for c in probe.call_args_list))
