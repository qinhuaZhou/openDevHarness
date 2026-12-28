import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

from harness import test_environment as env
from harness.scratch import demo_directory


class Ephemeral(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.base = "sha256:" + "1"*64
        self.built = "sha256:" + "2"*64
        self.cid = "3"*64
        self.files = {"index.html":"index", "openapi.json":"{}"}
        self.data = b"fixture"
        self.receipt = b"Playwright HTTP PASS\nPlaywright UI PASS\nArtifact PASS " + env.digest(self.data).encode()
        self.report = {"steps":[], "ui_image":self.base}
        self.recheck = Mock()
        self.commands = []
        self.enterContext(patch("tempfile.TemporaryDirectory", side_effect=demo_directory))
        self.invoke = self.enterContext(patch.object(env, "invoke", side_effect=self.execute))
        self.scan = self.enterContext(patch.object(env, "dependencies", return_value=True))

    def execute(self, cmd, **kwargs):
        self.commands.append(cmd)
        if cmd[1:3] == ["image","inspect"]:
            return json.dumps([dict(Id=self.base,Config={})]).encode()
        if cmd[1] == "create":
            self.assertIn("--pull=never", cmd)
            return self.cid.encode()
        if cmd[1] == "cp":
            names = {f.name for f in Path(cmd[2]).iterdir()}
            self.assertEqual(names, {"registration.cjs","ui_worker.py","service.pyz"})
            self.assertEqual((Path(cmd[2]) / "service.pyz").read_bytes(), self.data)
            self.assertEqual(cmd[3], self.cid+":/app")
            return b""
        if cmd[1] == "commit":
            return self.built.encode()
        if cmd[1] == "run":
            self.assertIn(self.built, cmd)
            self.assertIn("--network=none", cmd)
            self.assertIn("--read-only", cmd)
            self.assertNotIn("--mount", cmd)
            if isinstance(self.receipt, Exception):
                raise self.receipt
            return self.receipt
        if cmd[1] == "rm" or cmd[1:3] == ["image","rm"]:
            return b""
        self.fail(cmd)

    def exercise(self):
        env.exercise(self.files, self.data, self.report, self.recheck)

    def test_image_and_cleanup(self):
        self.exercise()
        self.assertEqual(self.report["running_image"], self.built)
        self.assertTrue(self.report["builder_removed"] and self.report["image_removed"])
        self.assertEqual(self.recheck.call_count, 2)
        self.assertEqual(self.commands[-1], ["docker","image","rm","--no-prune",self.built])
        self.scan.assert_called_once_with(self.built)

    def test_revocation_before_start(self):
        self.recheck.side_effect = ValueError("changed")
        with self.assertRaises(ValueError):
            self.exercise()
        self.assertNotIn("run", [c[1] for c in self.commands])
        self.assertTrue(self.report["image_removed"])

    def test_scan_blocks(self):
        self.scan.return_value = False
        with self.assertRaisesRegex(ValueError, "scan"):
            self.exercise()
        self.assertNotIn("run", [c[1] for c in self.commands])
        self.assertTrue(self.report["image_removed"])

    def test_timeout(self):
        self.receipt = subprocess.TimeoutExpired("docker", 100)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.exercise()
        self.assertEqual(self.commands[-2][:3], ["docker","rm","-f"])
        self.assertTrue(self.report["image_removed"])
        self.assertTrue(self.report["container_removed"])

    def test_bad_digest(self):
        self.receipt = self.receipt[:-1]
        with self.assertRaisesRegex(ValueError, "artifact"):
            self.exercise()
        self.assertTrue(self.report["image_removed"])
        self.assertNotIn("running_image", self.report)

    def test_remote_denied(self):
        with patch.dict(os.environ, DOCKER_HOST="tcp://lab.invalid"):
            with self.assertRaisesRegex(ValueError, "local"):
                env.local_daemon()
        self.invoke.assert_not_called()

    def test_wrong_merge_no_api(self):
        (self.root/"destination.json").write_text('{"project":7}')
        (self.root/"deployment.json").write_text(json.dumps(dict(environment="ephemeral-test", iid=2,
            project=7, merge_commit="1"*40, base_image=self.base)))
        with patch.object(env.project_audit, "audit") as api, patch.dict(os.environ, ODH_UI_IMAGE=self.base):
            with self.assertRaisesRegex(ValueError, "approval"):
                env.run(self.root,self.root,"2"*40,2,self.root,self.root/"token",self.root)
            api.assert_not_called()
        self.invoke.assert_not_called()
