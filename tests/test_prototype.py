import http.client
import json
from pathlib import Path
import subprocess
import sys
import unittest

from harness import prototype as p
from harness.browser import checked_files
from harness.delivery import ready, request
from harness.scratch import demo_directory


class Prototype(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.spec = json.loads(p.DEFAULT.read_bytes())
        self.plan = p.review(self.spec)

    def test_schema(self):
        op = self.plan["openapi"]["paths"]["/register"]["post"]
        schema = op["requestBody"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["required"], ["phone", "verified"])
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["verified"]["type"], "boolean")
        self.assertEqual(set(op["responses"]), {"200", "400"})

    def test_incompatible_fields(self):
        for fields in ([], self.spec["fields"] * 2, list(reversed(self.spec["fields"]))[:1]):
            with self.assertRaises(ValueError):
                p.review(dict(self.spec, fields=fields))
        with self.assertRaises(ValueError):
            p.review(dict(self.spec, path="/other"))

    def test_confirmation_bound_to_inputs(self):
        self.spec["title"] += "!"
        with self.assertRaises(ValueError):
            p.export(self.spec, self.root, self.plan["sha256"])
        self.assertFalse(list(self.root.iterdir()))
        out = p.export(self.spec, self.root)
        self.assertFalse((out / "project.patch").exists())

    def test_modified_patch_rejected(self):
        out = p.export(self.spec, self.root, self.plan["sha256"])
        self.assertIn("index.html", checked_files(out))
        with (out / "project.patch").open("ab") as patch:
            patch.write(b"edited")
        with self.assertRaises(ValueError):
            checked_files(out)

    def test_draft_cannot_run(self):
        with self.assertRaises(ValueError):
            checked_files(p.export(self.spec, self.root))

    def test_patch_and_http(self):
        self.spec["title"] = "<script>alert(1)</script>"
        plan = p.review(self.spec)
        out = p.export(self.spec, self.root, plan["sha256"])
        project = self.root / "app"
        project.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        subprocess.run(["git", "-c", "core.autocrlf=false", "apply", str(out / "project.patch")], cwd=project, check=True)
        self.assertEqual(json.loads((project / "openapi.json").read_bytes()), plan["openapi"])
        for name, expected in plan["files"].items():
            self.assertEqual(p.sha256((project / name).read_bytes()).hexdigest(), expected)
        subprocess.run([sys.executable, "-I", "-B", "acceptance.py"], cwd=project,
                       capture_output=True, check=True, timeout=25)
        proc = subprocess.Popen([sys.executable, "-I", "-B", str(project)], cwd=project)
        try:
            port = ready(project, proc)
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/")
            page = conn.getresponse().read().decode()
            self.assertIn("&lt;script&gt;", page)
            for data in ({}, {"phone": "10", "verified": "false"},
                         {"phone": "10", "verified": True, "other": 1}, [1]):
                conn.request("POST", "/register", json.dumps(data), {"Content-Type": "application/json"})
                res = conn.getresponse()
                self.assertEqual(res.status, 400)
                res.read()
            conn.close()
            for number, valid, expected in (("1-0", False, False), ("10", True, True), ("1 0", True, False)):
                self.assertIs(request(port, "/register", dict(phone=number, verified=valid)), expected)
        finally:
            proc.terminate()
            proc.wait(timeout=5)
