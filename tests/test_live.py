import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import live
from harness.quality import Evidence, verify_observations
from harness.scratch import demo_directory


class Integration(unittest.TestCase):
    def test_bundled_probe_on_trusted_fixtures_only(self):
        with demo_directory() as tmp:
            root = Path(tmp)
            shutil.copyfile(Path(live.__file__).with_name("probe.py"), root / "probe.py")
            for name, expected in (("fixed.py", True), ("broken.py", False)):
                with self.subTest(name=name):
                    shutil.copyfile(live.FIXED.with_name(name), root / "solution.py")
                    env = {k: v for k, v in os.environ.items() if k != "SONAR_TOKEN"}
                    env.update(TMPDIR=tmp, TMP=tmp, TEMP=tmp)
                    result = subprocess.check_output([sys.executable, "-I", "-B", "probe.py"],
                                                     cwd=tmp, env=env, timeout=25)
                    self.assertEqual(verify_observations(result), expected)

    def setUp(self):
        self.enterContext(patch.dict(os.environ, SONAR_TOKEN="private-value",
                                     SONAR_HOST_URL="https://sonar.invalid", ODH_SONAR_PROJECT="test"))
        self.which = self.enterContext(patch("harness.live.shutil.which", return_value="tool"))
        self.enterContext(patch.object(live.LocalScanners, "image", return_value="sha256:" + "f"*64))
        self.scan = self.enterContext(patch.object(live.LocalScanners, "scan"))

    def test_missing_tool(self):
        self.which.side_effect = lambda name: None if name == "trivy" else name
        report = live.run(True)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["checks"]["fixture"], "PASS")
        self.scan.assert_not_called()

    def test_preflight_never_uploads(self):
        report = live.run()
        self.assertEqual(report["status"], "READY")
        self.assertNotIn("private-value", json.dumps(report))
        self.scan.assert_not_called()

    def test_failure_has_no_receipt_or_diagnostics(self):
        self.scan.side_effect = ValueError("private-value")
        report = live.run(True)
        self.assertEqual(report["checks"]["secrets"], "ERROR")
        self.assertNotIn("receipt", report)
        self.assertNotIn("private-value", json.dumps(report))

    def test_receipt_matches_git(self):
        import time
        self.scan.side_effect = lambda name, target, data: Evidence(name, target, time.time(), True)
        report = live.run(True)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["revision"]["commit"], report["receipt"]["target"]["commit"])
        self.assertEqual(len(report["receipt"]["evidence"]), 4)
