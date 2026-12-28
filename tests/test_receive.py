import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from harness.quality import Evidence, policy_digest, digest, resource
from harness.receive import issue, openssl, receive, reconcile
from harness.scratch import demo_directory


class Receive(unittest.TestCase):
    def git(self, *args, data=None):
        return subprocess.check_output(["git", "-C", self.repo, *args], input=data, timeout=15)

    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.repo = self.root / "remote.git"
        self.grants = self.root / "grants"
        self.grants.mkdir()
        self.key = self.root / "signer.pem"
        self.key.write_bytes(openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"))
        (self.root / "public.pem").write_bytes(openssl("pkey", "-in", self.key, "-pubout"))
        self.config = dict(repository="lab/example", suite=digest(resource("probe.py")+resource("quality.py")),
                           policy=policy_digest())
        self.configure()
        subprocess.run(["git", "init", "-q", "--bare", self.repo], check=True)
        service = self.enterContext(patch("harness.receive.LocalScanners")).return_value
        service.image.return_value = "sha256:" + "1"*64
        service.scan.side_effect = lambda n, t, d: Evidence(n, t, time.time(), True)
        self.first = self.create("one")

    def configure(self):
        (self.root / "config.json").write_text(json.dumps(self.config))

    def create(self, name):
        tree = self.root / name
        tree.mkdir()
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Harness", "-c", "user.email=test@example.invalid",
                            *args], cwd=tree, capture_output=True, check=True)
        git("init", "-q", "-b", "candidate/" + name)
        (tree / "solution.py").write_text("pass\n")
        git("add", ".")
        git("commit", "-qm", name)
        claim = issue(tree, "refs/heads/candidate/" + name, "0"*40, "lab/example", self.key, self.grants)
        pack = subprocess.check_output(["git", "pack-objects", "--stdout", "--all"], cwd=tree)
        self.git("unpack-objects", data=pack)
        return claim

    def line(self, c):
        return "{old} {new} {ref}\n".format(**c)

    def check(self, *claims, **kw):
        receive(self.repo, self.root, [self.line(c) for c in claims], **kw)

    def test_batch_rollback_and_replay(self):
        second = self.create("two")
        self.check(second)
        with self.assertRaises(sqlite3.IntegrityError):
            self.check(self.first, second)
        self.check(self.first)
        with self.assertRaises(sqlite3.IntegrityError):
            self.check(self.first)

    def test_policy_and_target(self):
        for key in ("repository", "suite", "policy"):
            original = self.config[key]
            self.config[key] = "changed"
            self.configure()
            with self.assertRaises(ValueError):
                self.check(self.first)
            self.config[key] = original
        self.configure()
        for change in (dict(ref="refs/tags/v1"), dict(ref="refs/heads/main"),
                       dict(ref="refs/heads/candidate/wrong"), dict(new="0"*40), dict(old="1"*40)):
            with self.assertRaises(ValueError):
                self.check(dict(self.first, **change))
        self.check(self.first)

    def test_expiry_and_signature(self):
        with self.assertRaises(ValueError):
            self.check(self.first, clock=lambda: self.first["expires"])
        path = self.grants / (self.first["new"] + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(subprocess.CalledProcessError):
            self.check(self.first)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.check(self.first)

    def test_revoked_during_transaction_rolls_back(self):
        original = dict(self.config)
        def revoke():
            self.config["repository"] = "changed"
            self.configure()
            return time.time()
        with self.assertRaisesRegex(ValueError, "configuration changed"):
            self.check(self.first, clock=revoke)
        self.config = original
        self.configure()
        self.check(self.first)

    def test_receive_pack(self):
        second = self.create("two")
        ids = (self.first["new"] + "\n" + second["new"] + "\n").encode()
        pack = self.git("pack-objects", "--stdout", "--revs", data=ids)
        self.repo = self.root / "receiver.git"
        subprocess.run(["git", "init", "-q", "--bare", self.repo], check=True)
        hook = self.repo / "hooks/pre-receive"
        hook.write_text(f"#!{Path(sys.executable).as_posix()}\nimport sys\n"
                        f"sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})\n"
                        "from harness.receive import main\n"
                        f"sys.argv = ['hook', {str(self.root)!r}]\nraise SystemExit(main())\n",
                        encoding="utf8", newline="\n")
        hook.chmod(0o755)
        def send(*claims):
            request = b""
            for i, claim in enumerate(claims):
                line = self.line(claim).strip().encode()
                if not i:
                    line += b"\0report-status atomic"
                request += b"%04x" % (len(line)+4) + line
            return self.git("receive-pack", "--stateless-rpc", ".",
                            data=request + b"0000" + pack)
        bad = dict(second, ref="refs/heads/main")
        result = send(self.first, bad)
        self.assertIn(b"pre-receive hook declined", result)
        self.assertFalse(self.git("for-each-ref"))
        self.assertEqual(reconcile(self.repo, self.first), "UNCONFIRMED")
        result = send(self.first, second)
        self.assertIn(b"ok refs/heads/candidate/one", result)
        self.assertIn(b"ok refs/heads/candidate/two", result)
        for c in (self.first, second):
            self.assertEqual(self.git("rev-parse", c["ref"]).decode().strip(), c["new"])
            self.assertEqual(reconcile(self.repo, c), "DELIVERED")
        self.assertEqual(reconcile(self.repo, dict(second, new=self.first["new"])), "CONFLICT")
