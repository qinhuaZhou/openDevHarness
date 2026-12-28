import json
from pathlib import Path
import unittest

from harness import project, prototype, review_page
from harness.mr import git
from harness.scratch import demo_directory


class ReviewPage(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.spec = json.loads(prototype.DEFAULT.read_bytes())

    def test_inert_draft_and_changed_contract(self):
        self.spec["title"] = '<script>alert("example")</script>'
        folder = prototype.export(self.spec,self.root)
        raw = (folder/"review.json").read_bytes()
        html = review_page.build(folder).read_text(encoding="utf8")
        self.assertEqual(raw,(folder/"review.json").read_bytes())
        self.assertFalse((folder/"project.patch").exists())
        self.assertNotIn("<script",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertIn("default-src 'none'",html)
        self.assertIn(json.loads(raw)["sha256"],html)
        self.assertEqual(html.count("<details>"),8)
        (folder/"openapi.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            review_page.build(folder)

    def test_confirmed(self):
        folder = prototype.export(self.spec, self.root, prototype.review(self.spec)["sha256"])
        html = review_page.build(folder).read_text(encoding="utf8")
        self.assertIn("已确认",html)
        (folder/"project.patch").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            review_page.build(folder)

    def test_project_preview_and_drift(self):
        repo = self.root / "repo"
        repo.mkdir()
        git(repo,"init","-qb","main")
        (repo/"app").mkdir()
        (repo/"app/index.html").write_bytes(b"-- header\n<script>example()</script>\n")
        git(repo,"add",".")
        git(repo,"commit","-qm","base")
        folder = project.export(repo,"main","app",self.spec,self.root)
        html = review_page.build(folder,repo).read_text(encoding="utf8")
        self.assertNotIn("<script",html)
        self.assertIn("--- header",html)
        self.assertIn("app/index.html",html)
        self.assertIn("−2",html)
        git(repo,"commit","--allow-empty","-qm","advance")
        with self.assertRaises(ValueError):
            review_page.build(folder,repo)

    def test_generated_diff_header_is_data(self):
        patch = "--- /dev/null\n+++ b/index.html\n@@ -0,0 +1 @@\n+++ b/other\u202e\n"
        rendered = review_page.diff_sections({"files":{"index.html":"hash"}},patch)
        self.assertEqual(rendered.count("<summary>"),1)
        self.assertIn("+++ b/other",rendered)
        self.assertIn("[U+202E]",rendered)
