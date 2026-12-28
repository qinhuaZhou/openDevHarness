import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock, patch

from harness.mr import GitLab, git, prepare, submit
from harness.quality import Evidence, digest, policy_digest, resource, snapshot
from harness.receive import issue, openssl, receive
from harness.scratch import demo_directory


class Project(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.repo = self.root / "existing project"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.file = self.repo / "README.md"
        self.file.write_bytes(b"original")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")
        self.base = git(self.repo, "rev-parse", "HEAD").decode()
        self.file.write_bytes(b"local edit")
        git(self.repo, "add", ".")
        self.file.write_bytes(b"unstaged edit")
        self.data = b"pass\n"

    def test_isolated_repeatable_preview(self):
        status = git(self.repo, "status", "--porcelain")
        for _ in range(2):
            with prepare(self.repo, "main", self.data) as (path, rev):
                self.assertEqual(git(path, "show", "HEAD:README.md"), b"original")
                self.assertEqual(rev.base, self.base)
                self.assertEqual(rev.candidate, digest(self.data))
                self.assertEqual(getattr(self, "prev", rev), rev)
                self.prev = rev
            self.assertFalse(path.exists())
            self.assertEqual(git(self.repo, "branch", "--format=%(refname)"), b"refs/heads/main")
            self.assertEqual(git(self.repo, "status", "--porcelain"), status)
            self.assertEqual(self.file.read_bytes(), b"unstaged edit")

    def test_other_changes_blocked_and_cleanup(self):
        with self.assertRaisesRegex(ValueError, "only solution"):
            with prepare(self.repo, "main", self.data) as (path, rev):
                git(path, "rm", "--cached", "README.md")
                git(path, "commit", "--amend", "--no-edit")
                try:
                    snapshot(path, rev.ref, rev.base, project=True)
                finally:
                    git(path, "update-ref", rev.ref, rev.commit)
        self.assertFalse(path.exists())

    def test_signed_project_branch(self):
        key = self.root / "test.pem"
        key.write_bytes(openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"))
        (self.root / "public.pem").write_bytes(openssl("pkey", "-in", key, "-pubout"))
        grants = self.root / "grants"
        grants.mkdir()
        config = dict(repository="7", target_ref="refs/heads/main", policy=policy_digest(),
                      suite=digest(resource("probe.py") + resource("quality.py")))
        (self.root / "config.json").write_text(json.dumps(config))
        with prepare(self.repo, "main", self.data) as (path, rev), patch("harness.receive.LocalScanners") as factory:
            service = factory.return_value
            service.image.return_value = "sha256:" + "f"*64
            service.scan.side_effect = lambda n, t, d: Evidence(n, t, time.time(), True)
            claim = issue(path, rev.ref, rev.base, "7", key, grants, target_ref=config["target_ref"])
            line = "{old} {new} {ref}".format(**claim)
            self.assertEqual(claim["old"], "0"*40)
            git(self.repo, "commit", "-qm", "target moved")
            with self.assertRaisesRegex(ValueError, "Stale"):
                receive(self.repo, self.root, [line])
            git(self.repo, "update-ref", config["target_ref"], self.base)
            remote = self.root / "receiver.git"
            subprocess.run(["git", "init", "--bare", "-q", remote], check=True)
            def pack(revisions):
                return subprocess.check_output(["git", "pack-objects", "--stdout", "--revs"],
                                               cwd=self.repo, input=revisions.encode())
            git(remote, "unpack-objects", data=pack(self.base + "\n"))
            git(remote, "update-ref", config["target_ref"], self.base)
            hook = remote / "hooks/pre-receive"
            hook.write_text(f"#!{Path(sys.executable).as_posix()}\nimport sys\n"
                            f"sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})\n"
                            "from harness.receive import main\n"
                            f"sys.argv = ['hook', {str(self.root)!r}]\nraise SystemExit(main())\n",
                            encoding="utf8", newline="\n")
            hook.chmod(0o755)
            cmd = line.encode() + b"\0report-status atomic"
            request = b"%04x" % (len(cmd)+4) + cmd + b"0000" + pack(rev.commit+"\n^"+self.base+"\n")
            response = git(remote, "receive-pack", "--stateless-rpc", ".", data=request)
            self.assertIn(b"ok " + rev.ref.encode(), response)
            self.assertEqual(git(remote, "rev-parse", rev.ref).decode(), rev.commit)
            self.assertEqual(git(remote, "rev-parse", "main").decode(), self.base)

    def test_submit_recovers_timeout_and_reuses_branch(self):
        remote = "git@gitlab.invalid:lab/sample.git"
        git(self.repo, "remote", "add", "origin", remote)
        api = Mock(project=7)
        api.request.return_value = dict(ssh_url_to_repo=remote, id=7)
        api.review.return_value = 42
        with prepare(self.repo, "main", self.data) as (path, rev):
            args = (self.repo, path, rev, "main", api, None, None, b"suite", self.data)
            source = rev.ref[11:]
            heads = {"main": self.base}
            api.head.side_effect = heads.get
            def dispatch(repo, *cmd):
                if cmd[0] == "push":
                    self.assertEqual(cmd[-1], rev.commit + ":" + rev.ref)
                    heads[source] = rev.commit
                    raise subprocess.TimeoutExpired("git", 60)
                return git(repo, *cmd)
            with patch("harness.mr.git", side_effect=dispatch) as run, patch("harness.mr.check") as check, patch("harness.mr.issue") as signer:
                check.return_value = ("BLOCKED", "")
                with self.assertRaises(ValueError):
                    submit(*args)
                signer.assert_not_called()
                check.return_value = ("PASS", "")
                signer.return_value = dict(issued=time.time()-1, expires=time.time()+60)
                for _ in range(2):
                    self.assertEqual(submit(*args), 42)
                self.assertEqual(sum(c.args[1] == "push" for c in run.call_args_list), 1)
                api.review.assert_called_with(source, "main", rev.commit)
                signer.return_value = dict(issued=0, expires=1)
                with self.assertRaisesRegex(ValueError, "Expired"):
                    submit(*args)
                self.assertEqual(api.review.call_count, 2)
                heads[source] = self.base
                with self.assertRaisesRegex(ValueError, "differs"):
                    submit(*args)


class GitLabAPI(unittest.TestCase):
    def test_https_contract(self):
        api = GitLab("https://gitlab.invalid/lab", 7, "test-token")
        with patch("harness.mr.http.client.HTTPSConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"name":"candidate/a","commit":{"id":"abc"}}'
            self.assertEqual(api.head("candidate/a"), "abc")
            args = conn.return_value.request.call_args.args
            self.assertEqual(args[1], "/lab/api/v4/projects/7/repository/branches/candidate%2Fa")
            self.assertNotIn("test-token", args[1])
            self.assertEqual(args[3]["PRIVATE-TOKEN"], "test-token")
            response.status = 302
            with self.assertRaises(ValueError):
                api.head("main")

    def test_create_recover_reuse_reject(self):
        api = GitLab("https://gitlab.invalid", 7, "token")
        row = dict(source_project_id=7, target_project_id=7, source_branch="candidate/a",
                   target_branch="main", state="opened", sha="abc", iid=12)
        for replies in ([[], row], [[], TimeoutError(), [row]], [[row]]):
            with patch.object(api, "request", side_effect=replies) as call:
                self.assertEqual(api.review("candidate/a", "main", "abc"), 12)
                self.assertEqual(sum(len(c.args) == 2 for c in call.call_args_list), int(len(replies)>1))
        with patch.object(api, "request", return_value=[dict(row, sha="wrong")]):
            with self.assertRaises(ValueError):
                api.review("candidate/a", "main", "abc")

    def test_invalid_endpoints_and_results(self):
        from harness.mr import origin
        for url in ("http://lab", "https://user@host", "https://example.invalid:0", "https://a b"):
            with self.assertRaises(ValueError):
                GitLab(url, 1, "secret")
        for url in ("ssh://user:secret@lab.invalid/a", "git@lab.invalid:a\ngit@lab.invalid:b", "file:///lab"):
            with patch("harness.mr.git", return_value=url.encode()), self.assertRaises(ValueError):
                origin(None)
        api = GitLab("https://lab.invalid", 1, "token")
        with patch.object(api,"request",return_value={"name":"main","commit":{"id":None}}):
            with self.assertRaises(ValueError):
                api.head("main")
        with patch("harness.mr.http.client.HTTPSConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b" "*2**20 + b"1"
            with self.assertRaisesRegex(ValueError, "Oversized"):
                api.request("")
