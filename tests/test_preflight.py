import json
import os
import subprocess
import unittest
from unittest.mock import patch

from harness import preflight as pre
from harness.gate import IMAGE


class Readiness(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, SONAR_TOKEN="secret-value", ODH_SONAR_PROJECT="sample",
                                     SONAR_HOST_URL="https://example.invalid", ODH_UI_IMAGE="sha256:"+"1"*64))
        self.ready = {"python>=3.11":True, "git":True, "working_directory":True,
                      "docker":True, IMAGE:True}
        self.enterContext(patch.object(pre, "baseline", return_value={"git":True}))
        self.containers = self.enterContext(patch.object(pre, "container_checks", return_value=self.ready))
        self.diagnose = self.enterContext(patch.object(pre, "diagnose", return_value=self.ready))
        self.enterContext(patch.object(pre, "openssl", return_value=b"available"))
        self.enterContext(patch.object(pre.shutil, "which", return_value="found"))
        def probe(tool, *args, **kw):
            if tool == "docker":
                return os.environ["ODH_UI_IMAGE"]
            return "browser"
        self.probe = self.enterContext(patch.object(pre, "probe", side_effect=probe))
        self.exercise = self.enterContext(patch.object(pre, "exercise_browser", return_value=None))

    def test_available_is_not_verified(self):
        report = pre.inspect()
        self.assertFalse(report["external_services_verified"])
        self.assertTrue(all(row["status"] == "AVAILABLE" for row in report["stages"].values()))
        self.exercise.assert_not_called()
        for token in ("secret-value", "example.invalid", os.environ["ODH_UI_IMAGE"]):
            self.assertNotIn(token, json.dumps(report))
        self.assertNotIn("SONAR_TOKEN", self.probe.call_args_list[1].kwargs["env"])

    def test_ui_failure_is_separate_from_offline(self):
        self.exercise.side_effect = [None, None, "browser_permission_denied"]
        report = pre.inspect(True)
        self.assertEqual(report["stages"]["browser"]["missing"], ["ui"])
        self.assertEqual(report["stages"]["sign_template"]["missing"], ["ui"])
        self.assertEqual(report["stages"]["offline_project"]["missing"], [])
        self.assertEqual(report["stages"]["sign_generated"]["missing"], [])
        self.assertFalse(report["exercises"]["ui"])
        self.assertEqual(report["exercise_failures"], {"ui":"browser_permission_denied"})

    def test_bad_service_and_image(self):
        os.environ["SONAR_HOST_URL"] = "https://user:secret@example.invalid"
        os.environ["ODH_UI_IMAGE"] = "latest"
        report = pre.inspect()
        self.assertEqual(report["stages"]["sign_generated"]["missing"], ["ODH_UI_IMAGE", "SONAR_HOST_URL"])
        self.assertNotIn("secret", str(report))

    def test_missing_node_does_not_launch(self):
        self.probe.side_effect = lambda *a, **kw: None
        report = pre.inspect(True)
        self.exercise.assert_not_called()
        self.assertIn("node", report["stages"]["offline_project"]["missing"])

    def test_offline_only(self):
        report = pre.inspect(True, "offline_project")
        self.assertEqual(list(report["stages"]), ["offline_project"])
        self.exercise.assert_called_once_with("--script-only")
        self.containers.assert_not_called()
        self.diagnose.assert_not_called()
        self.probe.assert_called_once_with("node", "--version")
        pre.openssl.assert_not_called()

    def test_select_every_stage(self):
        full = pre.inspect(True)
        for name in pre.STAGES:
            self.exercise.reset_mock()
            report = pre.inspect(True, name)
            self.assertEqual(report["stages"], {name: full["stages"][name]})
            if name not in ("browser", "offline_project", "sign_template"):
                self.exercise.assert_not_called()


class BrowserDiagnostics(unittest.TestCase):
    @patch.object(pre.subprocess, "run")
    def test_fixed_codes(self, run):
        for line, expected in (
            (b"browserType.launch: spawn EPERM", "browser_permission_denied"),
            (b"browserType.launch: spawn EACCES", "browser_permission_denied"),
            (b"browserType.launch: Timeout 12000ms exceeded", "browser_launch_timeout"),
            (b"browserType.launch: other", "browser_launch_failed"),
            (b"Playwright check failed: Command 'node' timed out after 90 seconds", "node_timeout"),
            (b"RuntimeError: Service exited", "service_startup_failed"),
            (b"Playwright check failed: Startup timeout", "service_startup_failed"),
            (b"unknown private error", "check_failed"),
        ):
            with self.subTest(line=line):
                run.return_value = subprocess.CompletedProcess([], 1, b"private", line + b"\r\nprivate")
                self.assertEqual(pre.exercise_browser(None), expected)

    @patch.object(pre.subprocess, "run")
    def test_runner_errors(self, run):
        for error, expected in ((subprocess.TimeoutExpired("private", 105), "exercise_timeout"),
                                (PermissionError("private"), "runner_permission_denied"),
                                (OSError("private"), "runner_error")):
            run.side_effect = error
            self.assertEqual(pre.exercise_browser("--api-only"), expected)

    @patch.object(pre.subprocess, "run")
    def test_exercise_environment(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
        with patch.dict(os.environ, NODE_PATH="modules", ODH_BROWSER="edge", NODE_OPTIONS="private",
                        ANTHROPIC_API_KEY="private", SONAR_TOKEN="private", PRIVATE_VALUE="private"):
            self.assertIsNone(pre.exercise_browser("--script-only"))
        env = run.call_args.kwargs["env"]
        self.assertEqual((env["NODE_PATH"], env["ODH_BROWSER"]), ("modules", "edge"))
        self.assertNotIn("private", env.values())

