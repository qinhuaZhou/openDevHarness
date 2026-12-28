import json
from pathlib import Path
import shutil
import subprocess
import unittest

from harness import console
from harness.scratch import demo_directory


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory()))
        self.run = self.root / ("1"*12)
        self.run.mkdir()
        secret = "</script>PRIVATE_KEY"
        report = dict(agent="codex", status="PASS", rounds=[dict(status="BLOCKED", feedback=secret),
                                                            dict(status="PASS")],
                      tokens=23, elapsed_s=1.5, cost=secret)
        (self.run/"report.json").write_text(json.dumps(report))
        (self.run/"review.json").write_text(json.dumps(dict(status="REVIEW",
            changes={"private/index.html":"M", "confidential.txt":"A"}, prototype=secret)))

    def test_allowlist_and_csp(self):
        page = console.build(self.root).read_text(encoding="utf8")
        for private in ("PRIVATE_KEY", "confidential", "private/", "innerHTML", "@@NONCE@@", "@@DATA@@"):
            self.assertNotIn(private, page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("index.html", page)
        self.assertEqual(page.count("</script>"), 1)
        rows = console.snapshot(self.root)["rows"]
        self.assertEqual(len(rows), 2)
        dev = next(r for r in rows if r["kind"] == "开发")
        self.assertEqual(dev["tokens"], 23)
        self.assertEqual([e[1] for e in dev["events"]], ["BLOCKED", "PASS"])

    def test_nested_reports_not_loaded(self):
        (self.run/"gate.json").write_text("{")
        folder = self.run / "private" / ("b"*12)
        folder.mkdir(parents=True)
        shutil.copyfile(self.run/"report.json", folder/"report.json")
        report = console.snapshot(self.root)
        self.assertEqual(report["excluded"], 1)
        self.assertEqual(len(report["rows"]), 2)

    def test_blind_and_delivery(self):
        (self.run/"blind.json").write_text(json.dumps(dict(mode="paired", complete=True,
            rows={"A":[dict(case="events", status="ERROR")], "private":[]})))
        (self.run/"delivery.json").write_text(json.dumps(dict(status="ERROR", failed_step="start",
            steps=["review", "start"], cleaned=True)))
        rows = {r["kind"]:r for r in console.snapshot(self.root)["rows"]}
        self.assertEqual(rows["盲测"]["events"], [["A / events","ERROR",None]])
        self.assertEqual(rows["交付"]["events"][1][1], "ERROR")

    @unittest.skipUnless(shutil.which("node"), "Node required for console behavior")
    def test_filter_and_detail(self):
        page = console.build(self.root).read_text(encoding="utf8")
        script = page.split("<script nonce=", 1)[1].split(">",1)[1].split("</script>")[0]
        dom = """
        const assert=require("node:assert/strict");
        class Element{
          constructor(){this.children=[];this.value=""}
          append(...kids){this.children.push(...kids)}
          replaceChildren(){this.children=[]}
          setAttribute(k,v){this[k]=v}
          get firstElementChild(){return this.children[0]}
        }
        const ids={};
        const document={createElement:()=>new Element(),getElementById:id=>ids[id]??=new Element()};
        """
        checks = """
        assert.equal(ids.list.children.length,2);
        ids.query.value="codex";ids.query.oninput();
        assert.equal(ids.list.children.length,1);
        assert.equal(ids.detail.children[0].children[0].textContent,"开发详情");
        ids.query.value="";ids.kind.value="审核";ids.kind.onchange();
        ids.list.children[0].onclick();
        assert.equal(ids.detail.children[0].children[0].textContent,"审核详情");
        ids.state.value="ERROR";ids.state.onchange();
        assert.equal(ids.detail.children[0].className,"empty");
        """
        result = subprocess.run(["node","-"],input=(dom+script+checks).encode(),capture_output=True,timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_contradictory_status(self):
        data = dict(status="PASS", steps=["audit","container","audit"], cleaned=True, failed_step="audit")
        row = console.extract("delivery", data)
        self.assertEqual(row["status"], "ERROR")
        self.assertEqual([e[1] for e in row["events"]], ["PASS","PASS","ERROR","PASS"])
        data.pop("failed_step")
        data["cleaned"] = False
        self.assertEqual(console.extract("delivery", data)["status"], "ERROR")
        del data["cleaned"]
        self.assertEqual(console.extract("delivery", data)["status"], "UNKNOWN")
        for rounds in ([], [{"status":"ERROR"}], [{"status":"PASS"}]*2):
            self.assertEqual(console.extract("report", dict(status="PASS", rounds=rounds, agent="demo"))["status"], "ERROR")

