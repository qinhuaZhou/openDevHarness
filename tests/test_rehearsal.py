import json
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from harness import rehearsal
from harness.scratch import demo_directory


class Rehearsal(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory()))
        self.publish = self.enterContext(patch("harness.mr.publish_review"))
        self.sign = self.enterContext(patch.object(rehearsal.project_gate, "sign_claim"))
        self.addCleanup(self.sign.assert_not_called)
        self.addCleanup(self.publish.assert_not_called)

    @unittest.skipUnless(shutil.which("node"), "Requires Node for the real form script")
    def test_local(self):
        result = rehearsal.run(self.root)
        self.assertEqual(result["status"], "PASS", result)
        self.assertEqual(result["artifact"], result["running_artifact"])
        self.assertEqual(result["files"], 5)
        self.assertEqual(result["criteria"], 3)
        self.assertEqual(result["approval"], "simulated")
        self.assertFalse(result["published"])
        self.assertTrue(result["cleaned"])
        self.assertEqual(sum(result["results"]), 1)

    def test_gate_failure(self):
        with patch.object(rehearsal.project_gate, "verify", side_effect=ValueError("hidden")), \
                patch.object(rehearsal.project_mr, "run") as preview:
            result = rehearsal.run(self.root)
            preview.assert_not_called()
        self.assertEqual(result["failed_step"], "gate")
        self.assertTrue(result["cleaned"])
        self.assertNotIn("hidden", json.dumps(result))

    def test_wrong_preview(self):
        with patch.object(rehearsal.project_gate, "exercise"), \
                patch.object(rehearsal.project_mr, "run", return_value=dict(status="OPENED")), \
                patch.object(rehearsal.project_delivery, "run") as deliver:
            result = rehearsal.run(self.root)
            deliver.assert_not_called()
        self.assertEqual(result["failed_step"], "preview")
        self.assertNotIn("merge_commit", result)
