import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

from harness import project, project_gate as gate
from harness.mr import git
from harness.prototype import DEFAULT
from harness.receive import openssl, receive
from harness.scratch import demo_directory


class ProjectGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(demo_directory())).resolve()
        cls.repo = cls.root / "repo"
        cls.repo.mkdir()
        git(cls.repo, "init", "-q", "-b", "main")
        (cls.repo / "test_project.py").write_text("raise RuntimeError('never run on host')")
        git(cls.repo, "add", ".")
        git(cls.repo, "commit", "-qm", "base")
        args = (cls.repo, "main", "apps/register", json.loads(DEFAULT.read_bytes()), cls.root)
        cls.draft = project.export(*args)
        cls.review = json.loads((cls.draft / "review.json").read_bytes())
        cls.folder = project.export(*args, cls.review["sha256"])

    def setUp(self):
        self.directory = Path(self.enterContext(demo_directory())).resolve()
        self.grants = self.directory / "grants"
        self.grants.mkdir()
        self.config = self.directory / "config.json"
        self.key = self.directory / "test.pem"
        self.options = (self.config, self.key, self.grants)
        self.policy = gate.policy(self.review, "7")
        self.config.write_text(json.dumps(self.policy))

    def test_offline_never_authorizes(self):
        with patch.object(gate, "exercise") as browser:
            report = gate.verify(self.repo, self.folder)
        self.assertEqual(report["status"], "LOCAL_PASS")
        self.assertEqual(report["python_files"], 4)
        self.assertTrue(browser.call_args.kwargs["script_only"])
        self.assertNotIn("grant", report)
        self.assertEqual(git(self.repo, "branch", "--format=%(refname)"), b"refs/heads/main")

    def test_bad_syntax_outside_module(self):
        (self.directory / "bad.py").write_text("if :")
        with self.assertRaisesRegex(ValueError, "syntax"):
            gate.syntax_check(self.directory)

    def test_browser_failure_denies_grant(self):
        self.mock_services()
        gate.exercise.side_effect = RuntimeError("browser failed")
        with self.assertRaisesRegex(RuntimeError, "browser failed"):
            gate.verify(self.repo, self.folder, self.options)
        self.assertFalse(list(self.grants.iterdir()))

    def test_draft_blocked(self):
        with self.assertRaises(ValueError):
            gate.verify(self.repo, self.draft)

    def test_policy_mismatch(self):
        self.config.write_text(json.dumps(dict(self.policy, review="0"*64)))
        with self.assertRaises(ValueError):
            gate.verify(self.repo, self.folder, self.options)
        self.assertFalse(list(self.grants.iterdir()))

    def mock_services(self):
        self.enterContext(patch("tempfile.TemporaryDirectory", side_effect=demo_directory))
        self.enterContext(patch.object(gate.LocalScanners, "image", return_value="sha256:"+"1"*64))
        self.enterContext(patch.object(gate, "check", return_value=("PASS", "")))
        for function in ("registration", "dependencies", "sonar"):
            self.enterContext(patch.object(gate, function, return_value=True))
        self.enterContext(patch.object(gate, "exercise"))
        def invoke(command, *args, **kwargs):
            if command[0] == "docker":
                self.assertIn("--network=none", command)
                self.assertIn("--read-only", command)
                self.assertIn("--project", command)
                result = dict(planned=1, ran=1, passed=1, failures=0, errors=0, skipped=0,
                              expectedFailures=0, unexpectedSuccesses=0)
                return ("ODH_RESULT_"+command[-1]+"="+json.dumps(result)).encode()
            if command[0] == "trivy":
                self.assertTrue((Path(command[-1])/"test_project.py").is_file())
                self.assertNotEqual(args[0], Path(command[-1]))
                self.assertEqual(Path(command[command.index("--ignorefile")+1]).read_bytes(), b"")
                return b'{"SchemaVersion":2,"ArtifactType":"filesystem","Results":[]}'
            self.assertEqual(command[0], "gitleaks")
            self.assertIn("--ignore-gitleaks-allow", command)
            self.assertTrue((Path(command[2])/"test_project.py").is_file())
            self.assertEqual(len(list((Path(command[2])/"apps/register").iterdir())), 5)
            self.assertNotEqual(args[0], Path(command[2]))
            self.assertEqual(Path(command[command.index("--gitleaks-ignore-path")+1]).read_bytes(), b"")
            return b"[]"
        return self.enterContext(patch.object(gate, "invoke", side_effect=invoke))

    def test_missing_project_tests(self):
        self.mock_services().side_effect = lambda *a, **kw: b"Ran 0 tests"
        with self.assertRaisesRegex(ValueError, "No passing project suite"):
            gate.verify(self.repo, self.folder, self.options)
        self.assertFalse(list(self.grants.iterdir()))

    def test_signed_and_received(self):
        self.key.write_bytes(openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"))
        (self.directory / "public.pem").write_bytes(openssl("pkey", "-in", self.key, "-pubout"))
        self.mock_services()
        report = gate.verify(self.repo, self.folder, self.options)
        self.assertEqual(report["steps"], ["review", "module_tests", "project_syntax", "project_tests", "image",
                                          "dependencies", "secrets", "sonarqube", "registration", "browser"])
        claim = report["grant"]

        self.assertEqual(claim["tree"], self.review["tree"])
        self.assertEqual(claim["version"], 3)
        line = "{old} {new} {ref}".format(**claim)
        self.config.write_text(json.dumps(dict(self.policy, tree="0"*40)))
        with self.assertRaises(ValueError):
            receive(self.repo, self.directory, [line])
        self.config.write_text(json.dumps(dict(self.policy, review="f"*64)))
        with self.assertRaises(ValueError):
            receive(self.repo, self.directory, [line])
        self.config.write_text(json.dumps(self.policy))
        self.receive_objects(claim)
        with self.assertRaises(sqlite3.IntegrityError):
            receive(self.repo, self.directory, [line])

    def receive_objects(self, claim):
        line = "{old} {new} {ref}".format(**claim)
        remote = self.directory / "receiver.git"
        remote.mkdir()
        git(remote, "init", "--bare", "-q")
        def pack(revs):
            return git(self.repo, "pack-objects", "--stdout", "--revs", data=revs.encode(), raw=True)
        git(remote, "unpack-objects", data=pack(claim["base"]+"\n"))
        git(remote, "update-ref", "refs/heads/main", claim["base"])
        hook = remote / "hooks/pre-receive"
        hook.write_text(f"#!{Path(sys.executable).as_posix()}\nimport sys\n"
                        f"sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})\n"
                        "from harness.receive import main\n"
                        f"sys.argv = ['hook', {str(self.directory)!r}]\nraise SystemExit(main())\n",
                        encoding="utf8", newline="\n")
        hook.chmod(0o755)
        cmd = line.encode() + b"\0report-status atomic"
        request = b"%04x" % (len(cmd)+4) + cmd + b"0000" + pack(claim["new"]+"\n^"+claim["base"]+"\n")
        result = git(remote, "receive-pack", "--stateless-rpc", ".", data=request)
        self.assertIn(b"ok "+claim["ref"].encode(), result)
        self.assertEqual(git(remote, "rev-parse", claim["ref"]).decode(), claim["new"])
        self.assertEqual(git(remote, "rev-parse", "main").decode(), claim["base"])
        return remote

    def prepare_submission(self):
        from harness import mr
        self.mock_services()
        self.key.write_bytes(openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"))
        (self.directory / "public.pem").write_bytes(openssl("pkey", "-in", self.key, "-pubout"))
        self.claim = gate.verify(self.repo, self.folder, self.options)["grant"]
        remote = "git@gitlab.invalid:lab/project.git"
        dest = dict(server="https://gitlab.invalid", project=7, ssh_url_to_repo=remote)
        (self.directory / "destination.json").write_text(json.dumps(dest))
        token = self.directory / "token"
        token.write_text("test")
        git(self.repo, "remote", "add", "origin", remote)
        self.addCleanup(git, self.repo, "remote", "remove", "origin")
        self.args = (self.repo, self.folder, self.directory, token)
        self.api = self.enterContext(patch.object(mr.GitLab, "request"))
        self.api.return_value = dict(id=7, ssh_url_to_repo=remote)

    def test_project_preview_and_draft(self):
        from harness.project_mr import run
        with patch("harness.mr.GitLab") as api:
            with self.assertRaises(ValueError):
                run(self.repo, self.draft)
            result = run(self.repo, self.folder)
            api.assert_not_called()
        self.assertEqual(result["status"], "PREVIEW")
        self.assertEqual(result["tree"], self.review["tree"])
        self.assertEqual(len(result["changes"]), 5)
        self.assertEqual(git(self.repo, "branch", "--format=%(refname)"), b"refs/heads/main")

    def test_project_invalid_grants_never_contact_gitlab(self):
        from harness.project_mr import run
        from harness.receive import sign_claim
        import subprocess
        self.prepare_submission()
        for change in (dict(version=2), dict(repository="8"), dict(tree="1"*40),
                       dict(issued=0, expires=1), dict(expires=self.claim["issued"] + 301)):
            sign_claim(dict(self.claim, **change), self.key, self.grants)
            with self.subTest(change=change), self.assertRaises(ValueError):
                run(*self.args)
        (self.grants / (self.claim["new"] + ".sig")).write_bytes(b"invalid")
        with self.assertRaises(subprocess.CalledProcessError):
            run(*self.args)
        self.api.assert_not_called()

    def test_project_submit_timeout_retry_and_target_drift(self):
        import subprocess
        from harness.project_mr import run
        self.prepare_submission()
        c = self.claim
        source = c["ref"][11:]
        heads = {"main": c["base"]}
        opened = []
        pushes = []
        def request(endpoint, payload=None, **kw):
            if not endpoint:
                return self.api.return_value
            if endpoint.startswith("/merge_requests?"):
                return opened
            self.assertEqual(endpoint, "/merge_requests")
            opened.append(dict(payload, iid=17, source_project_id=7, target_project_id=7,
                               state="opened", sha=c["new"]))
            raise TimeoutError()
        def dispatch(repo, *cmd):
            if cmd[0] != "push":
                return git(repo, *cmd)
            self.assertEqual(cmd[-1], c["new"] + ":" + c["ref"])
            self.assertIn("--force-with-lease=" + c["ref"] + ":", cmd)
            pushes.append(cmd)
            receive(repo, self.directory, ["{old} {new} {ref}".format(**c)])
            heads[source] = c["new"]
            raise subprocess.TimeoutExpired("git", 60)
        self.api.side_effect = request
        with patch("harness.mr.git", side_effect=dispatch), patch("harness.mr.GitLab.head", side_effect=heads.get):
            for _ in range(2):
                self.assertEqual(run(*self.args)["iid"], 17)
            heads[source] = c["base"]
            with self.assertRaisesRegex(ValueError, "differs"):
                run(*self.args)
            heads["main"] = c["new"]
            with self.assertRaisesRegex(ValueError, "stale"):
                run(*self.args)
        self.assertEqual(len(pushes), 1)
        self.assertEqual(len(opened), 1)

    def test_destination_and_revocation_before_post(self):
        from harness.project_mr import run
        self.prepare_submission()
        row = self.api.return_value
        self.api.return_value = dict(row, ssh_url_to_repo="git@gitlab.invalid:other.git")
        with self.assertRaisesRegex(ValueError, "SSH"):
            run(*self.args)
        def request(endpoint):
            if not endpoint:
                return row
            self.assertTrue(endpoint.startswith("/merge_requests?"))
            self.config.write_text("{}")
            return []
        self.api.side_effect = request
        with patch("harness.mr.GitLab.head", side_effect=lambda name: self.claim["base" if name=="main" else "new"]):
            with self.assertRaisesRegex(ValueError, "Approval"):
                run(*self.args)

    def test_audit_consumed_grant_and_merge(self):
        from harness.project_audit import audit
        from harness.receive import sign_claim, consumed_grant
        from harness import project_mr, project_delivery
        self.prepare_submission()
        c = self.claim
        heads = {"main":c["base"]}
        opened = []
        def push(repo, *command):
            if command[0] != "push":
                return git(repo, *command)
            self.assertEqual(command[-1], c["new"]+":"+c["ref"])
            receiver = self.receive_objects(c)
            heads[c["ref"][11:]] = git(receiver, "rev-parse", c["ref"]).decode()
            return b""
        def submit_request(endpoint, payload=None):
            if not endpoint:
                return self.api.return_value
            if endpoint.startswith("/merge_requests?"):
                return opened
            self.assertEqual(endpoint, "/merge_requests")
            opened.append(dict(payload, iid=20, source_project_id=7, target_project_id=7,
                               state="opened",sha=heads[payload["source_branch"]]))
            return opened[0]
        self.api.side_effect = submit_request
        with patch("harness.mr.git", side_effect=push), patch("harness.mr.GitLab.head", side_effect=heads.get):
            submitted = project_mr.run(*self.args)
        self.assertEqual(submitted["status"], "OPENED")
        self.assertEqual(submitted["iid"], 20)
        merged = git(self.repo, "commit-tree", c["tree"], "-p", c["base"], "-p", c["new"],
                     "-m", "merged").decode()
        (self.directory / "approval.json").write_text(json.dumps(dict(rule="QA", minimum=1, approvers=[17])))
        args = (self.repo, self.folder, self.directory, self.directory / "token", 20, merged)
        sign_claim(dict(c, nonce="e"*32), self.key, self.grants)
        self.assertEqual(consumed_grant(self.directory, c["new"]), c)
        git(self.repo, "update-ref", c["target_ref"], merged, c["base"])
        self.addCleanup(git, self.repo, "update-ref", c["target_ref"], c["base"], merged)
        row = dict(iid=20, source_branch=c["ref"][11:], target_branch="main", state="merged",
                   source_project_id=7, target_project_id=7, sha=c["new"], author=dict(id=2),
                   merge_commit_sha=merged, squash_commit_sha=None,
                   head_pipeline=dict(project_id=7, id=29, sha=c["new"], status="success"))
        rule = dict(approvals_required=1, name="QA", rule_type="regular", approved=True,
                    approved_by=[dict(id=17, state="active")], overridden=False)
        replies = {"":self.api.return_value, "/merge_requests/20":row,
                   "/merge_requests/20/approval_state":dict(approval_rules_overwritten=False, rules=[rule]),
                   "/repository/branches/main":dict(name="main", commit=dict(id=merged))}
        def request(endpoint, **kwargs):
            self.assertNotIn("payload", kwargs)
            return replies[endpoint]
        self.api.side_effect = request
        result = audit(*args)
        self.assertEqual(result["status"], "AUDITED")
        self.assertEqual(result["pipeline"], 29)
        self.assertEqual(result["approvals"], 1)
        self.assertNotIn("nonce", result)
        delivered = project_delivery.run(self.repo, self.folder, merged, self.directory)
        self.assertEqual(delivered["status"], "PASS", delivered)
        self.assertEqual(delivered["artifact"], delivered["running_artifact"])
        self.assertEqual(submitted["commit"], result["candidate"])
        for name in ("candidate", "tree", "review", "merge_commit"):
            self.assertEqual(delivered[name], result[name])
        with sqlite3.connect(self.directory / "used.sqlite") as db:
            db.execute("UPDATE receipts SET accepted=?", (c["expires"],))
        with self.assertRaisesRegex(ValueError, "consumption"):
            consumed_grant(self.directory, c["new"])
        with db:
            db.execute("UPDATE receipts SET accepted=?,body=?", (c["issued"],b"edited"))
        import subprocess
        with self.assertRaises(subprocess.CalledProcessError):
            consumed_grant(self.directory, c["new"])
        with db:
            db.execute("DELETE FROM used")
        db.close()
        self.api.reset_mock()
        with self.assertRaisesRegex(ValueError, "consumption"):
            audit(*args)
        self.api.assert_not_called()

    def test_check_grant_offline_and_origin(self):
        from harness.project_mr import run
        self.prepare_submission()
        result = run(*self.args[:-1])
        self.assertEqual(result["status"], "GRANT_VALID")
        self.assertEqual(result["expires"], self.claim["expires"])
        self.assertNotIn("nonce",result)
        self.assertNotIn("grant",result)
        git(self.repo, "remote", "set-url", "origin", "git@gitlab.invalid:another/project.git")
        with self.assertRaisesRegex(ValueError, "SSH"):
            run(*self.args)
        self.api.assert_not_called()

    def test_existing_file_secret_blocks_before_signing(self):
        runner = self.mock_services()
        good = runner.side_effect
        def scan(command,*args,**kwargs):
            if command[0] == "gitleaks":
                return b'[{"File":"test_project.py","RuleID":"test"}]'
            return good(command,*args,**kwargs)
        runner.side_effect = scan
        with self.assertRaisesRegex(ValueError, "Secret scan"):
            gate.verify(self.repo,self.folder,self.options)
        self.assertFalse(list(self.grants.iterdir()))
