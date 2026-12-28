import json
import os
import subprocess
from harness.scratch import demo_directory
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from harness.adapters import Settings
from harness.__main__ import EXAMPLE, publish, run
from harness.gate import check, smells


class Flow(unittest.TestCase):
    def setUp(self):
        name = self.enterContext(demo_directory())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(name)
        self.remote = str(Path(name) / "remote.git")
        subprocess.run(["git", "init", "--bare", "-q", self.remote], check=True)

    def execute(self, repairs=1):
        code = run(SimpleNamespace(action="demo", repairs=repairs))
        self.assertEqual(code, int(not repairs))
        return next(Path("runs").iterdir())

    def push(self, folder):
        publish(folder, self.remote, EXAMPLE, local_demo=True)

    def refs(self):
        return subprocess.check_output(["git", "-C", self.remote, "for-each-ref"])

    def test_repair_and_git(self):
        folder = self.execute()
        report = json.loads((folder/"report.json").read_text())
        self.assertEqual([r["status"] for r in report["rounds"]], ["BLOCKED", "PASS"])
        self.assertIn("test_concurrent", report["rounds"][0]["feedback"])
        self.push(folder)
        self.assertIn(b"refs/heads/candidate/", self.refs())

    def test_budget(self):
        with self.assertRaisesRegex(ValueError, "gate failed"):
            self.push(self.execute(0))
        self.assertFalse(self.refs())

    def test_tamper(self):
        folder = self.execute()
        (folder/"solution.py").write_text("pass")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.push(folder)
        self.assertFalse(self.refs())

    def test_smells(self):
        for code in ("eval('0')", "try: pass\nexcept: pass", "def :"):
            self.assertTrue(smells(code))

    def test_no_tests(self):
        self.assertEqual(check("pass", b"pass", False)[0], "BLOCKED")

    @patch("harness.__main__.check", side_effect=[("BLOCKED", "duplicate"), ("PASS", "ok")])
    @patch("harness.adapters.CodexAdapter.generate", return_value=("pass", {"input_tokens": 10}))
    def test_feedback(self, generate, check_mock):
        self.assertEqual(run(SimpleNamespace(action="codex", case=EXAMPLE, settings=Settings(),
                                             repairs=1, timeout=10)), 0)
        self.assertIn("duplicate", generate.call_args.args[0])
        self.assertTrue(check_mock.call_args.args[2])

    def test_direct_receive_honors_hook_and_conflict(self):
        import sys
        from harness.__main__ import deliver_local_fixture
        from harness.mr import git
        repo = Path("fixture")
        repo.mkdir()
        git(repo, "init", "-qb", "main")
        git(repo, "commit", "--allow-empty", "-qm", "v1")
        ref = "refs/heads/candidate/fixture"
        hook = Path(self.remote) / "hooks" / "pre-receive"
        hook.write_text(f"#!{Path(sys.executable).as_posix()}\nraise SystemExit(1)\n",
                        encoding="utf8", newline="\n")
        hook.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "rejected"):
            deliver_local_fixture(repo, self.remote, ref)
        self.assertFalse(self.refs())
        hook.unlink()
        deliver_local_fixture(repo, self.remote, ref)
        first = git(self.remote, "rev-parse", ref)
        self.assertEqual(first, git(repo, "rev-parse", "HEAD"))
        git(repo, "commit", "--allow-empty", "-qm", "v2")
        with self.assertRaisesRegex(ValueError, "rejected"):
            deliver_local_fixture(repo, self.remote, ref)
        self.assertEqual(git(self.remote, "rev-parse", ref), first)

    def test_direct_receive_denies_non_bare(self):
        from harness.__main__ import deliver_local_fixture
        from harness.mr import git
        repo = Path("fixture")
        repo.mkdir()
        git(repo, "init", "-qb", "main")
        with self.assertRaisesRegex(ValueError, "bare"):
            deliver_local_fixture(repo, repo, "refs/heads/candidate/demo")
