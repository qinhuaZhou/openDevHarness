import json
from pathlib import Path
import unittest
from unittest.mock import patch

from harness import delivery
from harness.scratch import demo_directory


class Delivery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory()))

    def run_demo(self):
        report = delivery.run(self.root)
        self.assertEqual(json.loads((self.root / report["id"] / "delivery.json").read_bytes()), report)
        self.assertTrue(report["cleaned"])
        return report

    def test_repeat_and_cleanup(self):
        first = self.run_demo()
        second = self.run_demo()
        self.assertEqual(first["status"], "PASS", first)
        self.assertEqual(second["status"], "PASS", second)
        self.assertEqual(first["artifact"], second["artifact"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["observations"], {"accounts": ["60123"], "events": ["60123"]})
        self.assertEqual(first["steps"], ["review", "merge", "recheck", "build", "start", "health", "e2e"])

    def test_review_denied(self):
        with patch.object(delivery, "review_fixture", return_value=False):
            report = self.run_demo()
            self.assertEqual(report["failed_step"], "review")
            self.assertNotIn("merge_commit", report)

    def test_merged_revision_rechecked(self):
        with patch.object(delivery, "check", side_effect=[("PASS", ""), ("BLOCKED", "")]):
            report = self.run_demo()
            self.assertEqual(report["failed_step"], "recheck")
            self.assertNotIn("artifact", report)

    def test_start_failure(self):
        with patch.object(delivery, "launch", side_effect=OSError("sensitive details")):
            report = self.run_demo()
            self.assertEqual(report["failed_step"], "start")
            self.assertNotIn("sensitive", str(report))

    def test_wrong_running_version(self):
        with patch.object(delivery, "request", return_value={"ok": True, "artifact": "other"}):
            report = self.run_demo()
            self.assertEqual(report["failed_step"], "health")
            self.assertNotIn("e2e", report["steps"])

    def test_reject_artifact_change(self):
        artifact = self.root / "service.pyz"
        artifact.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            delivery.launch(artifact, "0"*64)

    def test_unhealthy_business_result_preserves_evidence(self):
        real_request = delivery.request

        def duplicate(port, path, payload=None):
            result = real_request(port, path, payload)
            if path == "/records":
                result["events"].append("60123")
            return result

        with patch.object(delivery, "request", side_effect=duplicate):
            report = self.run_demo()
            self.assertEqual(report["status"], "ERROR")
            self.assertEqual(report["failed_step"], "e2e")
            self.assertEqual(report["observations"]["events"], ["60123", "60123"])

    def test_real_node_archive(self):
        import shutil
        import subprocess
        from harness import prototype
        if not shutil.which("node"):
            self.skipTest("Node is optional")
        _, files = prototype.generate(json.loads(prototype.DEFAULT.read_bytes()))
        contents = {k:v.encode() for k,v in files.items() if k != "acceptance.py"}
        archive, checksum = delivery.package_files(self.root, contents)
        command = ["node", str(Path(delivery.__file__).with_name("registration.cjs"))]
        for page_hash, success in ((delivery.digest(contents["index.html"]), True), ("0"*64, False)):
            work = self.root / page_hash
            work.mkdir()
            copy = work / archive.name
            shutil.copyfile(archive, copy)
            with delivery.launch(copy, checksum) as proc:
                try:
                    port = delivery.ready(work, proc)
                    args = command + [str(port), "--script-only", "--artifact", checksum, page_hash,
                                      delivery.digest(contents["openapi.json"])]
                    result = subprocess.run(args, timeout=15, capture_output=True)
                    self.assertEqual(result.returncode == 0, success, result.stderr)
                    self.assertEqual(("Artifact PASS "+checksum).encode() in result.stdout, success)
                finally:
                    proc.terminate()

    def test_incomplete_cleanup(self):
        result = delivery.run(self.root, scenario=lambda root, report: report.update(image_removed=False))
        self.assertFalse(result["cleaned"])
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["failed_step"], "cleanup")

