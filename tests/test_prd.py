from hashlib import sha256
import json
from pathlib import Path
import unittest

from harness import browser, prd, project, prototype
from harness.mr import git
from harness.scratch import demo_directory


class Markdown(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.path = prototype.EXAMPLE / "registration.md"
        self.spec = prd.read_spec(self.path)
        self.text = self.spec["markdown"]

    def test_equivalent_contract_and_trace(self):
        plan, files = prototype.generate(self.spec)
        self.assertEqual(files, prototype.generate(prd.read_spec(prototype.DEFAULT))[1])
        self.assertEqual(plan["prd"]["sha256"], sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(len(plan["prd"]["acceptance"]), 3)
        for row in plan["prd"]["acceptance"]:
            self.assertIn("def " + row["test"].split(".")[1] + "(", files["acceptance.py"])
        out = prototype.export(self.spec, self.root, plan["sha256"])
        self.assertEqual(browser.checked_files(out), files)

    def test_changed_background_invalidates_confirmation(self):
        plan = prototype.review(self.spec)
        changed = {"markdown": self.text.replace("用户使用", "新用户使用")}
        self.assertEqual(plan["files"], prototype.review(changed)["files"])
        with self.assertRaises(ValueError):
            prototype.export(changed, self.root, plan["sha256"])

    def test_labels_escaped_and_newlines_preserved(self):
        text = self.text.replace("注册账号", "<button>").replace("\n", "\r\n")
        plan, files = prototype.generate({"markdown": "\ufeff" + text})
        self.assertIn("&lt;button&gt;", files["index.html"])
        self.assertEqual(plan["openapi"]["paths"]["/register"]["post"]["summary"], "<button>")
        self.assertEqual(plan["prototype"]["markdown"], "\ufeff" + text)

    def test_fail_closed(self):
        for change in ("## 背景", "- phone = 第二个号码", "- extra = 其他", "- 新增审核规则",
                       "- " + next(iter(prd.CRITERIA)), "## 其它", "\0", "x"*65537):
            with self.subTest(change=change[:10]), self.assertRaises(ValueError):
                prototype.review({"markdown": self.text + "\n" + change})
        for change in ("phone =", "验收标准", "不得开户", "verified =", "# 注册"):
            with self.assertRaises(ValueError):
                prototype.review({"markdown": self.text.replace(change, "")})

    def test_project_revalidation(self):
        repo = self.root / "repo"
        repo.mkdir()
        git(repo, "init", "-qb", "main")
        git(repo, "commit", "--allow-empty", "-qm", "base")
        args = repo, "main", "apps/register", self.spec, self.root
        draft = project.export(*args)
        plan = json.loads((draft / "review.json").read_bytes())
        out = project.export(*args, plan["sha256"])
        self.assertEqual(project.checked_project(out, repo)[0]["prd"], plan["prd"])
        review = out / "review.json"
        review.write_bytes(review.read_bytes().replace(b"test_reject", b"test_ignore"))
        with self.assertRaises(ValueError):
            project.checked_project(out, repo)

    def test_html_intake_does_not_import_scripts(self):
        from harness import pair, review_page
        spec = prd.read_spec(self.path.with_suffix(".html"))
        raw = spec["html"] + "<script>throw Error('not-a-model-input')</script>"
        plan, files = prototype.generate({"html":raw})
        self.assertEqual(files,prototype.generate(self.spec)[1])
        self.assertEqual(plan["prd"]["sha256"],sha256(raw.encode()).hexdigest())
        self.assertNotIn("not-a-model-input",files["index.html"])
        folder = prototype.export({"html":raw},self.root,plan["sha256"])
        self.assertNotIn("not-a-model-input",pair.prompt(folder, plan["sha256"]))
        html = review_page.build(folder).read_text(encoding="utf8")
        self.assertIn("not-a-model-input",html)
        self.assertNotIn("<script>",html)
        with self.assertRaises(ValueError):
            prototype.export(spec, self.root, plan["sha256"])

    def test_html_refuses_incompatible_prototype(self):
        raw = prd.read_spec(self.path.with_suffix(".html"))["html"]
        for old, new in (("maxlength=\"64\"","maxlength=\"9\""),("phone","other"),
                         ("</form>","<input name='extra'></form>"), ("</form>","<select></select></form>"),
                         ("<main>", "<main><script src='https://example.invalid'></script>"),
                         ("id=\"number\"","id=\"lost\""), ("<main>", "<main id='number'>"),
                         ("/register", "/another")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                prototype.review({"html":raw.replace(old,new)})
