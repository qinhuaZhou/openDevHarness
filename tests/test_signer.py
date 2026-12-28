from io import BytesIO
import json
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

from harness import signer
from harness.receive import openssl
from . import test_project_gate as fixtures


class Signer(unittest.TestCase):
    setUpClass = classmethod(fixtures.ProjectGate.setUpClass.__func__)
    mock_services = fixtures.ProjectGate.mock_services

    def setUp(self):
        fixtures.ProjectGate.setUp(self)
        self.key.write_bytes(openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"))
        self.public = self.directory / "public.pem"
        self.public.write_bytes(openssl("pkey", "-in", self.key, "-pubout"))
        self.mock_services()
        self.enterContext(patch('tempfile.TemporaryDirectory', side_effect=lambda **kw: fixtures.demo_directory()))
        self.args = self.repo, self.folder, self.directory, self.key, self.review["sha256"]

    def test_only_one_digest(self):
        value = json.dumps({"review": self.args[-1]}).encode()
        self.assertEqual(signer.request(BytesIO(value)), self.args[-1])
        for data in (value*2, value+b" "*600, value[:-1]+b',"key":"override"}',
                     value[:-1]+b','+value[1:], b'{"review":"x"}'):
            with self.assertRaises(ValueError):
                signer.request(BytesIO(data))

    def test_replay_does_not_resign(self):
        result = signer.issue(*self.args)
        self.assertEqual(result["status"], "AUTHORIZED")
        with patch.object(signer.project_gate, "verify", side_effect=AssertionError):
            self.assertEqual(signer.issue(*self.args), dict(result, status="EXISTING"))
            with patch.object(signer.time, "time", return_value=result["expires"]):
                with self.assertRaisesRegex(ValueError, "Expired"):
                    signer.issue(*self.args)
            for item in self.grants.iterdir():
                item.unlink()
            with self.assertRaises(FileNotFoundError):
                signer.issue(*self.args)

    def test_busy(self):
        db = sqlite3.connect(self.directory / "signer.sqlite")
        self.addCleanup(db.close)
        db.execute("BEGIN IMMEDIATE")
        with self.assertRaises(sqlite3.OperationalError):
            signer.issue(*self.args)
        self.assertFalse(list(self.grants.iterdir()))

    def test_invalid_public_key(self):
        self.public.write_bytes(b"invalid")
        with self.assertRaises(subprocess.CalledProcessError):
            signer.issue(*self.args)
        self.assertFalse(list(self.grants.iterdir()))

    def test_cli_does_not_expose_paths(self):
        cmd = [sys.executable, "-B", "-m", "harness.signer", "--repo", self.repo, "--folder",
               self.folder, "--protected", self.directory, "--key", self.key]
        result = subprocess.run(cmd, input=json.dumps({"review":"0"*64}).encode(),
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(json.loads(result.stdout), {"status":"BLOCKED"})


    def test_explicit_renewal_rechecks(self):
        result = signer.issue(*self.args)
        with patch.object(signer.time, "time", return_value=result["expires"] + 1):
            with patch.object(signer.project_gate, "exercise", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    signer.issue(*self.args, renew_expired=True)
            renewed = signer.issue(*self.args, renew_expired=True)
            self.assertEqual(renewed["status"], "RENEWED")
            self.assertGreater(renewed["expires"], result["expires"])
            self.assertEqual(renewed["revision"], result["revision"])
            self.assertEqual(signer.issue(*self.args, renew_expired=True)["status"], "EXISTING")

    def test_partial_write_blocks(self):
        original = signer.os.link
        def crash(src, dst):
            if dst.suffix == ".json":
                raise OSError
            original(src, dst)
        with patch.object(signer.os, "link", side_effect=crash):
            with self.assertRaises(OSError):
                signer.issue(*self.args)
        self.assertFalse(list(self.grants.glob("*.json")))
        with self.assertRaises(FileNotFoundError):
            signer.issue(*self.args, renew_expired=True)

