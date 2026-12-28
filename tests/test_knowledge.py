import json
from pathlib import Path
import unittest
from unittest.mock import patch

from harness import knowledge as kb
from harness.mr import git
from harness.scratch import demo_directory


class Knowledge(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-qb", "main")
        docs = {"api.py":"def register(phone):\n    return '用户注册'\n",
                "guide.md":"帐号注册 register\n" + "数据"*240,
                "admin.md":"hidden register 内部资料", "other.md":"secret register"}
        for path, text in docs.items():
            (self.repo / path).write_bytes(text.encode())
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")
        self.config = self.root / "knowledge.json"
        self.settings = dict(project="shop", repo=str(self.repo), role="dev",
                             commit=git(self.repo, "rev-parse", "HEAD").decode(),
                             documents=[dict(path=name, project="other" if name=="other.md" else "shop",
                                             roles=["admin"] if name=="admin.md" else ["dev"],
                                             kind="python" if name.endswith(".py") else "guide") for name in docs])
        self.save()

    def save(self):
        self.config.write_text(json.dumps(self.settings))

    def test_acl_before_loading(self):
        with patch.object(kb, "git", wraps=git) as call:
            report = kb.search(self.config, "register")
            for item in call.call_args_list:
                self.assertNotIn("admin.md", item.args)
                self.assertNotIn("other.md", item.args)
        self.assertEqual([r["path"] for r in report["results"]], ["api.py", "guide.md"])
        self.assertEqual(kb.search(self.config, "hidden secret")["results"], [])
        self.settings["role"] = "guest"
        self.save()
        with patch.object(kb, "git") as call:
            self.assertEqual(kb.search(self.config, "register")["results"], [])
            call.assert_not_called()

    def test_chinese_version_and_budget(self):
        (self.repo / "api.py").write_text("changed")
        git(self.repo, "commit", "-qam", "advance")
        answer = kb.search(self.config, "用户注册", budget=512)
        self.assertEqual(answer["commit"], self.settings["commit"])
        self.assertIn("用户注册", answer["results"][0]["excerpt"])
        self.assertLessEqual(len(kb.encode(answer)), 512)
        self.assertEqual(kb.search(self.config, "changed")["results"], [])

    def test_invalid_inputs(self):
        for kwargs in (dict(limit=True), dict(limit=11), dict(budget=400), dict(budget=30000)):
            with self.assertRaises(ValueError):
                kb.search(self.config, "register", **kwargs)
        for path in ("../README", "x:y", "/abs", "a/./b", ".git/config", "*.md", "a\\b"):
            self.settings["documents"][0]["path"] = path
            self.save()
            with self.assertRaises(ValueError):
                kb.search(self.config, "register")

    def test_revocation_during_lookup(self):
        def revoke(*args, **kwargs):
            self.settings["role"] = "guest"
            self.save()
            return git(*args, **kwargs)
        with patch.object(kb, "git", side_effect=revoke), self.assertRaisesRegex(ValueError, "changed"):
            kb.search(self.config, "register")

    def test_symlink_denied(self):
        oid = git(self.repo, "hash-object", "-w", "--stdin", data=b"admin.md").decode()
        git(self.repo, "update-index", "--add", "--cacheinfo", "120000", oid, "api.py")
        git(self.repo, "commit", "-qm", "link")
        self.settings["commit"] = git(self.repo, "rev-parse", "HEAD").decode()
        self.save()
        with self.assertRaisesRegex(ValueError, "Invalid document"):
            kb.search(self.config, "register")

    def test_stdio_process(self):
        import subprocess
        import sys
        messages = [
            dict(id=1, method="tools/list"),
            dict(id=2, method="initialize", params=dict(protocolVersion="2025-11-25", capabilities={},
                                                       clientInfo=dict(name="test", version="1"))),
            dict(method="notifications/initialized"),
            dict(id=3, method="tools/list"),
            dict(id=4, method="tools/call", params=dict(name="search_knowledge", arguments={"query":"注册"})),
            dict(id=5, method="tools/call", params=dict(name="search_knowledge",
                                                      arguments={"query":"register","role":"admin"})),
            dict(id=6, method="tools/call", params=dict(name="shell", arguments={})),
            dict(id=7, method="resources/read"),
        ]
        data = b"".join(json.dumps(dict(m, jsonrpc="2.0")).encode()+b"\n" for m in messages)
        response = subprocess.run([sys.executable, "-B", "-m", "harness.knowledge_mcp", self.config],
                                  input=data, capture_output=True, timeout=20, check=True)
        self.assertEqual(response.stderr, b"")
        rows = [json.loads(line) for line in response.stdout.splitlines()]
        self.assertEqual([row["id"] for row in rows], list(range(1, 8)))
        self.assertEqual(rows[0]["error"]["code"], -32002)
        self.assertEqual([t["name"] for t in rows[2]["result"]["tools"]], ["search_knowledge"])
        reply = json.loads(rows[3]["result"]["content"][0]["text"])
        self.assertEqual(len(reply["results"]), 2)
        self.assertNotIn("admin.md", str(rows))
        self.assertNotIn(str(self.root), str(rows))
        self.assertEqual([r["error"]["code"] for r in rows[4:]], [-32602, -32602, -32601])

    def test_mcp_scope_change_and_injection(self):
        from harness.knowledge_mcp import Session
        session = Session(self.config)
        session.phase = "ready"
        def call(method, **params):
            return session.handle(dict(id=1, jsonrpc="2.0", method=method, params=params))
        self.assertEqual(len(call("tools/list")["result"]["tools"]), 1)
        for key in ("config", "expected_config", "commit", "repo", "documents", "project", "role"):
            result = call("tools/call", name="search_knowledge", arguments={"query":"admin", key:"admin"})
            self.assertIn("error", result)
        self.settings["role"] = "admin"
        self.save()
        self.assertEqual(call("tools/list")["result"]["tools"], [])
        self.assertIn("error", call("tools/call", name="search_knowledge", arguments={"query":"hidden"}))

    def test_bounded_transport(self):
        from io import BytesIO
        from harness.knowledge_mcp import serve
        stream = BytesIO(b"x"*75000 + b'\n{bad}\n{"id":"next","method":"ping","jsonrpc":"2.0"}\n')
        sink = BytesIO()
        serve(self.config, stream, sink)
        large, bad, ping = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual(large["error"]["code"], -32600)
        self.assertEqual(bad["error"]["code"], -32700)
        self.assertEqual(ping["result"], {})

    def model_setup(self):
        from harness import __main__ as cli
        from harness.adapters import Settings
        from types import SimpleNamespace
        self.settings["model_context"] = dict(agent="codex",model="approved",budget=1024)
        self.settings["documents"][0]["send_to_model"] = True
        self.settings["documents"][2]["send_to_model"] = True
        self.save()
        return SimpleNamespace(action="codex",model="approved",case=cli.EXAMPLE,settings=Settings(model="approved"),
                               repairs=1,timeout=30,knowledge=self.config,query="register")

    def test_model_disclosure_scope(self):
        with self.assertRaisesRegex(ValueError,"approved"):
            kb.model_context(self.config,"register","codex","approved")
        self.model_setup()
        meta, result = kb.model_context(self.config,"register","codex","approved")
        self.assertEqual(meta["documents"],1)
        self.assertIn("api.py",result)
        for hidden in ("guide.md","admin.md","other.md"):
            self.assertNotIn(hidden,result)
        for agent,model in (("codex","changed"),("claude","approved"),("codex",None)):
            with self.assertRaises(ValueError):
                kb.model_context(self.config,"register",agent,model)

    def test_revoke_before_repair(self):
        from harness import __main__ as cli
        args = self.model_setup()
        def revoke(*a,**kw):
            self.settings["documents"][0]["send_to_model"] = False
            self.save()
            return "BLOCKED","failed"
        with patch.object(cli.CodexAdapter,"generate",return_value=("pass",None)) as model, \
                patch.object(cli,"check",side_effect=revoke):
            self.assertEqual(cli.run(args,output=self.root/"runs"),1)
            self.assertEqual(model.call_count,1)
            prompt = model.call_args.args[0]
            self.assertIn("用户注册",prompt)
            self.assertNotIn("hidden",prompt)
            raw = next((self.root/"runs").glob("*/report.json")).read_text(encoding="utf8")
            self.assertNotIn("用户注册",raw)
            self.assertNotIn("api.py",raw)
            self.assertEqual(json.loads(raw)["status"],"ERROR")

    def test_context_cannot_be_removed_on_resume(self):
        from harness import __main__ as cli
        args = self.model_setup()
        with patch.object(cli.CodexAdapter,"generate",return_value=("pass",None)) as model, \
                patch.object(cli,"check",return_value=("PASS","")):
            self.assertEqual(cli.run(args,output=self.root/"runs"),0)
            args.resume = next((self.root/"runs").iterdir())
            args.knowledge = args.query = None
            with self.assertRaises(ValueError):
                cli.run(args)
            model.assert_called_once()
