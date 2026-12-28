import json
from pathlib import Path
import shutil
import unittest

from harness import project
from harness.mr import git
from harness.prototype import DEFAULT
from harness.scratch import demo_directory


class ProjectPatch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.repo = self.root / "sample repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "README").write_text("keep")
        self.app = self.repo / "apps" / "registration"
        self.app.mkdir(parents=True)
        (self.app / "index.html").write_text("old page")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")
        self.spec = json.loads(DEFAULT.read_bytes())

    def export(self, confirm=None, prefix="apps/registration"):
        return project.export(self.repo, "main", prefix, self.spec, self.root, confirm)

    def test_review_update_and_apply(self):
        (self.repo / "README").write_text("staged")
        git(self.repo, "add", "README")
        (self.repo / "README").write_text("dirty")
        before = git(self.repo, "status", "--porcelain")
        draft = self.export()
        self.assertFalse((draft / "project.patch").exists())
        self.assertIn("-old page", json.loads((draft / "preview.json").read_bytes()))
        with self.assertRaises(ValueError):
            project.checked_files(draft, self.repo)
        plan = json.loads((draft / "review.json").read_bytes())
        self.assertEqual(plan["changes"]["apps/registration/index.html"], "M")
        self.assertEqual(len(plan["changes"]), 5)
        out = self.export(plan["sha256"])
        files = project.checked_files(out, self.repo)
        self.assertIn("index.html", files)
        self.assertEqual(git(self.repo, "status", "--porcelain"), before)
        self.assertEqual((self.repo / "README").read_text(), "dirty")
        self.assertEqual((self.app / "index.html").read_text(), "old page")
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain").count(b"worktree "), 1)
        git(self.repo, "apply", "--check", str(out / "project.patch"))
        (out / "project.patch").write_bytes(b"modified")
        with self.assertRaises(ValueError):
            project.checked_files(out, self.repo)

    def test_target_moves(self):
        plan = json.loads((self.export() / "review.json").read_bytes())
        git(self.repo, "commit", "--allow-empty", "-qm", "advance")
        with self.assertRaises(ValueError):
            self.export(plan["sha256"])

    @unittest.skipUnless(shutil.which("node"), "Node is optional for script checks")
    def test_browser_checks_project_and_rejects_stale_base(self):
        from harness.browser import run
        plan = json.loads((self.export() / "review.json").read_bytes())
        out = self.export(plan["sha256"])
        run(out, repo=self.repo, script_only=True)
        git(self.repo, "commit", "--allow-empty", "-qm", "advance")
        with self.assertRaises(ValueError):
            run(out, repo=self.repo, script_only=True)

    def test_paths(self):
        for prefix in ("../app", ".git/hooks", "C:/app", "apps//x", "README/x", "Apps/registration"):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                self.export(prefix=prefix)

    def test_symlink_blocked(self):
        oid = git(self.repo, "hash-object", "-w", "--stdin", data=b"elsewhere").decode()
        git(self.repo, "update-index", "--add", "--cacheinfo", "120000", oid, "apps/registration/solution.py")
        git(self.repo, "commit", "-qm", "link")
        with self.assertRaises(ValueError):
            self.export()

    def merged(self, wrong_parent=False, wrong_tree=False):
        from harness.project_gate import revision
        plan = json.loads((self.export() / "review.json").read_bytes())
        folder = self.export(plan["sha256"])
        rev = revision(self.repo, plan)
        tree = rev.tree if not wrong_tree else git(self.repo, "rev-parse", "HEAD^{tree}").decode()
        candidate = rev.commit
        if wrong_parent:
            candidate = git(self.repo, "commit-tree", tree, "-p", rev.base, "-m", "unreviewed").decode()
        merged = git(self.repo, "commit-tree", tree, "-p", rev.base, "-p", candidate, "-m", "merge").decode()
        git(self.repo, "update-ref", "refs/heads/main", merged, rev.base)
        return folder, merged

    def test_merged_delivery(self):
        from harness.project_delivery import run
        folder, merged = self.merged()
        before = git(self.repo, "status", "--porcelain")
        result = run(self.repo, folder, merged, self.root)
        self.assertEqual(result["status"], "PASS", result)
        self.assertEqual(result["artifact"], result["running_artifact"])
        self.assertIn("assets", result["steps"])
        self.assertTrue(result["cleaned"])
        self.assertEqual(result["observations"], {"accounts": ["60123"], "events": ["60123"]})
        self.assertEqual(git(self.repo, "status", "--porcelain"), before)
        with self.assertRaises(ValueError):
            project.checked_project(folder, self.repo)
        git(self.repo, "update-ref", "refs/heads/main", result["base"], merged)
        stale = run(self.repo, folder, merged, self.root)
        self.assertEqual(stale["failed_step"], "recheck")

    def test_unreviewed_parent_same_tree(self):
        from harness.project_delivery import run
        result = run(self.repo, *self.merged(wrong_parent=True), self.root)
        self.assertEqual(result["failed_step"], "recheck")
        self.assertNotIn("artifact", result)

    def test_changed_merge_tree(self):
        from harness.project_delivery import run
        result = run(self.repo, *self.merged(wrong_tree=True), self.root)
        self.assertEqual(result["failed_step"], "recheck")
        self.assertNotIn("artifact", result)

    def test_non_merge_rejected(self):
        from harness.project_delivery import run
        for sha in ("HEAD", git(self.repo, "rev-parse", "HEAD").decode()):
            result = run(self.repo, self.root, sha, self.root)
            self.assertEqual(result["failed_step"], "merge")
            self.assertTrue(result["cleaned"])
