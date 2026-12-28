import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from harness.__main__ import EXAMPLE
from harness.scratch import demo_directory
from harness.quality import Verifier, Evidence, snapshot, SCANS, verify_observations


class Quality(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory()))
        self.git("init", "-q", "-b", "candidate")
        (self.root / "solution.py").write_bytes((EXAMPLE / "fixed.py").read_bytes())
        self.git("add", "solution.py")
        self.git("commit", "-qm", "candidate")
        self.ref = "refs/heads/candidate"
        self.base = "0" * 40
        self.clock = 1000
        self.service = Mock()
        self.service.image.return_value = "sha256:" + "1" * 64
        self.service.scan.side_effect = self.clean
        self.verifier = Verifier(self.service, clock=lambda: self.clock)

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "core.autocrlf=false", "-c", "user.name=Harness", "-c",
                                        "user.email=test@example.invalid", *args], cwd=self.root).strip().decode()

    def clean(self, name, target, data):
        return Evidence(name, target, self.clock, True)

    def verify(self):
        return self.verifier.verify(self.root, self.ref, self.base)

    def test_committed_bytes_and_tree(self):
        (self.root / "solution.py").write_bytes(b"uncommitted")
        receipt = self.verify()
        self.assertEqual(receipt.target.tree, self.git("rev-parse", "HEAD^{tree}"))
        self.assertEqual(receipt.target.commit, self.git("rev-parse", "HEAD"))
        self.assertEqual(len(receipt.evidence), len(SCANS))
        self.assertEqual(self.service.scan.call_args.args[2], (EXAMPLE / "fixed.py").read_bytes())

    def test_failure_each_scan(self):
        for bad in SCANS:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.service.scan.side_effect = lambda n, t, d: Evidence(n, t, self.clock, n != bad)
                self.verify()

    def test_interruption(self):
        self.service.scan.side_effect = subprocess.TimeoutExpired("secret", 1)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.verify()

    def test_invalid_evidence(self):
        for result in (None, Evidence("wrong", None, 1, True)):
            with self.assertRaises(ValueError):
                self.service.scan.side_effect = None
                self.service.scan.return_value = result
                self.verify()

    def test_expired(self):
        def slow(name, target, data):
            self.clock += 200
            return self.clean(name, target, data)
        self.service.scan.side_effect = slow
        with self.assertRaises(ValueError):
            self.verify()

    def test_switch_same_commit(self):
        def switch(*args):
            if args[0] == SCANS[-1]:
                self.git("switch", "-qc", "other")
            return self.clean(*args)
        self.service.scan.side_effect = switch
        with self.assertRaises(ValueError):
            self.verify()

    def test_base_and_extra_files(self):
        with self.assertRaises(ValueError):
            snapshot(self.root, self.ref, "a" * 40)
        parent = self.git("rev-parse", "HEAD")
        (self.root / "extra").write_text("extra")
        self.git("add", "extra")
        self.git("commit", "-qm", "extra")
        with self.assertRaises(ValueError):
            snapshot(self.root, self.ref, parent)

    def test_separate_assertions(self):
        for filename, allowed in (("fixed.py", True), ("broken.py", False)):
            data = (EXAMPLE / filename).read_bytes()
            (self.root / "solution.py").write_bytes(data)
            probe = Path(__file__).resolve().parents[1] / "harness" / "probe.py"
            (self.root / "probe.py").write_bytes(probe.read_bytes())
            import sys
            output = subprocess.check_output([sys.executable, "-I", "probe.py"], cwd=self.root)
            self.assertEqual(verify_observations(output), allowed)
        self.assertFalse(verify_observations(b'{"pass":true}'))

    def test_stale_and_mismatched(self):
        from dataclasses import replace
        for mutate in (lambda t: Evidence("secrets", t, self.clock - 1, True),
                       lambda t: Evidence("secrets", replace(t, tree="other"), self.clock, True)):
            self.service.scan.side_effect = lambda n, target, d: mutate(target)
            with self.assertRaises(ValueError):
                self.verify()

    def test_publish_stops_before_push(self):
        import json
        from harness.__main__ import publish, digest
        data = (self.root / "solution.py").read_bytes()
        report = dict(status="PASS", suite=digest((EXAMPLE / "acceptance.py").read_bytes()),
                      rounds=[dict(status="PASS", sha256=digest(data))])
        (self.root / "report.json").write_text(json.dumps(report))
        with patch("harness.__main__.check", return_value=("PASS", "")), patch(
                "tempfile.TemporaryDirectory", side_effect=demo_directory), patch(
                "harness.__main__.Verifier.verify", side_effect=ValueError("scan failed")) as verify, patch(
                "subprocess.run") as command:
            with self.assertRaisesRegex(ValueError, "scan failed"):
                publish(self.root, "https://example.invalid/output.git", EXAMPLE)
            verify.assert_called_once()
            self.assertFalse(any("push" in call.args[0] for call in command.call_args_list))


class ScannerContracts(unittest.TestCase):
    def setUp(self):
        import os
        from harness.quality import Target, digest, resource
        from harness.scanners import LocalScanners
        self.enterContext(patch.dict(os.environ, SONAR_TOKEN="private", ODH_SONAR_PROJECT="project",
                                     SONAR_HOST_URL="https://sonar.invalid"))
        self.enterContext(patch("tempfile.TemporaryDirectory", side_effect=demo_directory))
        from harness.scanners import invoke
        self.real_invoke = invoke
        self.invoke = self.enterContext(patch("harness.scanners.invoke"))
        self.api = self.enterContext(patch("harness.scanners.sonar_get"))
        self.scanner = LocalScanners()
        self.data = b"pass"
        self.target = Target("refs/heads/test", "0"*40, "1"*40, "2"*40, digest(self.data),
                             digest(self.scanner.probe + resource("quality.py")),
                             "policy", "sha256:" + "3"*64)

    def passed(self, name):
        return self.scanner.scan(name, self.target, self.data).passed

    def test_secrets(self):
        for raw, expected in ((b"[]", True), (b'[{"RuleID":"key"}]', False), (b"null", False)):
            self.invoke.return_value = raw
            self.assertEqual(self.passed("secrets"), expected)

    def test_trivy(self):
        import json
        row = {"Class": "os-pkgs", "Target": "python"}
        report = {"SchemaVersion": 2, "Results": [row], "Metadata": {"ImageID": self.target.image}}
        self.invoke.return_value = json.dumps(report)
        self.assertTrue(self.passed("dependencies"))
        row["Vulnerabilities"] = [{"Severity": "HIGH"}]
        self.invoke.return_value = json.dumps(report)
        self.assertFalse(self.passed("dependencies"))
        self.invoke.return_value = b"{}"
        self.assertFalse(self.passed("dependencies"))

    def test_docker_boundary(self):
        def container(cmd, root, timeout):
            self.assertEqual({p.name for p in root.iterdir()}, {"probe.py", "solution.py"})
            self.assertIn("--network=none", cmd)
            self.assertIn("--read-only", cmd)
            self.assertIn(self.target.image, cmd)
            return b'{"passed":true}'
        self.invoke.side_effect = container
        self.assertFalse(self.passed("registration"))

    def test_sonar_task(self):
        from datetime import datetime, timezone

        def scanner(cmd, root, timeout):
            self.assertNotIn("private", str(cmd))
            self.assertIn("-Dsonar.branch.name=test", cmd)
            self.assertIn("-Dsonar.scm.revision=" + self.target.commit, cmd)
            (root / "report-task.txt").write_text(
                "projectKey=project\nserverUrl=https://sonar.invalid\nceTaskId=id\n")

        self.invoke.side_effect = scanner
        job = dict(id="id", type="REPORT", componentKey="project", status="SUCCESS", analysisId="a")
        gate = dict(status="OK", conditions=[{"status": "OK"}], ignoredConditions=False)
        for age, status, expected in ((0, "OK", True), (0, "ERROR", False), (600, "OK", False)):
            self.enterContext(patch("harness.scanners.time.time", return_value=2000))
            job["submittedAt"] = datetime.fromtimestamp(2000-age, timezone.utc).isoformat()
            gate["status"] = status
            record = dict(key="a", revision=self.target.commit)
            self.api.side_effect = [{"task": job}, {"analyses": [record]}, {"projectStatus": gate}]
            self.assertEqual(self.passed("sonarqube"), expected)
            if expected:
                self.assertEqual(self.api.call_args_list[-2].args[1],
                                 "/api/project_analyses/search?project=project&branch=test&ps=1")
                self.assertTrue(self.api.call_args.args[1].endswith("analysisId=a"))

        job["submittedAt"] = datetime.fromtimestamp(2000, timezone.utc).isoformat()
        for records in (None, [], [{}], [dict(record, key="other")], [dict(record, revision="0"*40)]):
            with self.subTest(records=records):
                self.api.side_effect = [{"task": job}, {"analyses": records}]
                self.assertFalse(self.passed("sonarqube"))

    def test_probe_timeout_cleans_up_without_sonar_token(self):
        import subprocess
        self.invoke.side_effect = self.real_invoke
        with patch("harness.scanners.subprocess.run") as run:
            run.side_effect = [subprocess.TimeoutExpired("docker", 25), subprocess.CompletedProcess([], 0)]
            with self.assertRaises(subprocess.TimeoutExpired):
                self.passed("registration")
            cleanup = run.call_args
            self.assertEqual(cleanup.args[0][:3], ["docker", "rm", "-f"])
            self.assertNotIn("SONAR_TOKEN", cleanup.kwargs["env"])

    def test_credentials_not_passed_to_model_or_other_scanners(self):
        from harness.adapters import Settings
        self.assertNotIn("SONAR_TOKEN", Settings().environment())
        with patch("harness.scanners.subprocess.run") as command:
            self.real_invoke(["trivy", "image"])
            self.assertNotIn("SONAR_TOKEN", command.call_args.kwargs["env"])
            with patch("harness.scanners.shutil.which", return_value="sonar-scanner.bat"):
                self.real_invoke(["sonar-scanner"])
            self.assertEqual(command.call_args.kwargs["env"]["SONAR_TOKEN"], "private")


    def test_scanner_controls_external_to_source(self):
        from harness import scanners
        root = Path(self.enterContext(demo_directory())).resolve()
        for name in (".gitleaks.toml",".gitleaksignore",".trivyignore","trivy.yaml"):
            (root/name).write_bytes(b"candidate")
        def runner(command,cwd):
            self.assertNotEqual(cwd,root)
            self.assertNotIn(root,cwd.parents)
            if command[0] == "gitleaks":
                self.assertEqual(Path(command[2]),root)
                config = Path(command[command.index("--config")+1])
                self.assertEqual(config.parent,cwd)
                self.assertIn("useDefault = true",config.read_text())
                ignore = Path(command[command.index("--gitleaks-ignore-path")+1])
            else:
                self.assertEqual(command[-1],str(root))
                ignore = Path(command[command.index("--ignorefile")+1])
            self.assertEqual(ignore.parent,cwd)
            self.assertEqual(ignore.read_bytes(),b"")
            return b"[]"
        self.assertTrue(scanners.secrets(root,runner=runner))
        self.assertEqual(scanners.trivy("fs",str(root),runner),b"[]")

    def test_filter_scanner_overrides(self):
        import os
        hidden = dict(TRIVY_IGNORE_UNFIXED="true",TRIVY_SKIP_FILES="*",GITLEAKS_CONFIG="other",
                      GITLAB_TOKEN="private",ANTHROPIC_API_KEY="private",OPENAI_API_KEY="private")
        with patch.dict(os.environ,**hidden), patch("harness.scanners.subprocess.run") as run:
            self.real_invoke(["trivy","image"])
            self.assertFalse(hidden.keys() & run.call_args.kwargs["env"].keys())
