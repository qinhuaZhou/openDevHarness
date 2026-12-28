from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from harness import browser, project, project_gate as gate, project_mr
from harness.mr import git
from harness.prototype import DEFAULT, EXAMPLE
from harness.scratch import demo_directory


class Generated(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-qb", "main")
        git(self.repo, "commit", "-qm", "base", "--allow-empty")
        self.candidate = self.root / "abc123abc123"
        self.candidate.mkdir()
        self.source = b"raise RuntimeError('must not run on the host')\n"
        (self.candidate / "solution.py").write_bytes(self.source)
        self.report = dict(schema_version=1, task_id=self.candidate.name, status="PASS",
                           phase="DONE", agent="codex",
                           requirement=sha256((EXAMPLE / "requirement.md").read_bytes()).hexdigest(),
                           suite=sha256((EXAMPLE / "acceptance.py").read_bytes()).hexdigest(),
                           rounds=[dict(status="PASS", sha256=sha256(self.source).hexdigest())])
        self.path = self.candidate / "report.json"
        self.path.write_text(json.dumps(self.report))
        self.args = (self.repo, "main", "app", json.loads(DEFAULT.read_bytes()), self.root)
        self.image = "sha256:" + "e"*64
        self.enterContext(patch.dict(os.environ, ODH_UI_IMAGE=self.image))

    def export(self, confirm=None):
        return project.export(*self.args, confirm, candidate=self.candidate)

    def confirmed(self):
        review = json.loads((self.export() / "review.json").read_bytes())
        return self.export(review["sha256"])

    def test_bad_report(self):
        for change in (dict(agent="demo"), dict(status="BLOCKED"), dict(task_id="wrong"),
                       dict(suite=""), dict(requirement=""), dict(rounds=[])):
            self.path.write_text(json.dumps(dict(self.report, **change)))
            with self.assertRaises(ValueError):
                self.export()

    def test_candidate_change_requires_review(self):
        draft = self.export()
        review = json.loads((draft / "review.json").read_bytes())
        self.assertFalse((draft / "project.patch").exists())
        (self.candidate / "solution.py").write_bytes(b"pass\n")
        with self.assertRaises(ValueError):
            self.export(review["sha256"])
        self.report["rounds"][0]["sha256"] = sha256(b"pass\n").hexdigest()
        self.path.write_text(json.dumps(self.report))
        with self.assertRaisesRegex(ValueError, "Review"):
            self.export(review["sha256"])

    def test_host_denies_and_preview_only(self):
        out = self.confirmed()
        with patch.object(browser, "exercise") as host:
            with self.assertRaisesRegex(ValueError, "isolated"):
                browser.run(out, repo=self.repo)
            host.assert_not_called()
        with self.assertRaisesRegex(ValueError, "isolated"):
            project.checked_project(out, self.repo)
        result = project_mr.run(self.repo, out)
        self.assertEqual(result["status"], "PREVIEW")
        self.assertEqual(git(self.repo, "cat-file", "blob", result["commit"]+":app/solution.py", raw=True),
                         self.source)

    def test_isolated_only(self):
        out = self.confirmed()
        with patch.object(gate, "exercise") as host, patch.object(gate, "check") as check, \
                patch.object(gate, "isolated_ui") as ui:
            check.return_value = ("PASS", "")
            report = gate.verify(self.repo, out)
            self.assertEqual(report["status"], "LOCAL_PASS")
            self.assertTrue(check.call_args.kwargs["docker"])
            self.assertTrue(ui.call_args.kwargs["script_only"])
            host.assert_not_called()
            os.environ.pop("ODH_UI_IMAGE")
            with self.assertRaisesRegex(ValueError, "ODH_UI_IMAGE"):
                gate.verify(self.repo, out)
            self.assertEqual(check.call_count, 1)

    def test_isolation_contract(self):
        out = self.confirmed()
        plan, files = project.checked_project(out, self.repo, allow_generated=True)
        policy = gate.policy(plan, "7")
        os.environ["ODH_UI_IMAGE"] = "sha256:" + "a"*64
        self.assertNotEqual(policy, gate.policy(plan, "7"))
        with patch("tempfile.TemporaryDirectory", side_effect=demo_directory), patch.object(gate, "invoke") as invoke:
            invoke.return_value = b"Playwright HTTP PASS\n"
            with self.assertRaisesRegex(ValueError, "Missing"):
                gate.isolated_ui(files, script_only=False)
            cmd = invoke.call_args.args[0]
            for option in ("--network=none", "--read-only", "--user=65534:65534", "--pull=never",
                           os.environ["ODH_UI_IMAGE"]):
                self.assertIn(option, cmd)
            invoke.return_value += b"Playwright UI PASS\n"
            gate.isolated_ui(files, script_only=False)
            invoke.side_effect = [subprocess.TimeoutExpired("docker", 100), b""]
            with self.assertRaises(subprocess.TimeoutExpired):
                gate.isolated_ui(files, script_only=True)
            self.assertEqual(invoke.call_args.args[0][:3], ["docker", "rm", "-f"])

    def test_generated_merge_isolated(self):
        from harness import project_delivery
        out = self.confirmed()
        rev = project_mr.run(self.repo, out)
        merged = git(self.repo, "commit-tree", rev["tree"], "-p", rev["base"], "-p",
                     rev["commit"], "-m", "merge").decode()
        git(self.repo, "update-ref", "refs/heads/main", merged, rev["base"])
        with patch.object(project_delivery.delivery, "verify_running") as local, \
                patch.object(project_delivery, "check", return_value=("PASS","")) as check, \
                patch.object(gate, "isolated_ui") as ui:
            result = project_delivery.run(self.repo, out, merged, self.root)
            self.assertEqual(result["status"], "ERROR")
            check.assert_not_called()
            ui.assert_not_called()
            result = project_delivery.run(self.repo, out, merged, self.root, isolated=True)
            self.assertEqual(result["status"], "PASS", result)
            self.assertEqual(result["mode"], "isolated-merge-check")
            self.assertTrue(check.call_args.kwargs["docker"])
            self.assertFalse(ui.call_args.kwargs["script_only"])
            self.assertEqual(sha256(ui.call_args.kwargs["archive"]).hexdigest(), result["artifact"])
            ui.side_effect = ValueError("unavailable")
            result = project_delivery.run(self.repo, out, merged, self.root, isolated=True)
            self.assertEqual(result["failed_step"], "browser")
            self.assertNotIn("running_artifact", result)
            local.assert_not_called()

    def test_container_requires_correct_artifact_receipt(self):
        files = {"index.html":"test", "openapi.json":"{}"}
        with patch("tempfile.TemporaryDirectory", side_effect=demo_directory), patch.object(gate, "invoke") as invoke:
            invoke.return_value = b"Playwright HTTP PASS\nPlaywright UI PASS\n"
            with self.assertRaisesRegex(ValueError, "Missing"):
                gate.isolated_ui(files, script_only=False, archive=b"archive")
            invoke.return_value += b"Artifact PASS " + sha256(b"archive").hexdigest().encode() + b"\n"
            gate.isolated_ui(files, script_only=False, archive=b"archive")
            self.assertIn("--artifact", invoke.call_args.args[0])
