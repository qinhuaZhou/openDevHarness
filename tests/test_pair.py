import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from harness import __main__ as cli, browser, pair, project, project_gate as gate, prototype
from harness.adapters import Settings
from harness.mr import git
from harness.scratch import demo_directory


class Paired(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.spec = json.loads(prototype.DEFAULT.read_bytes())
        self.plan, self.files = prototype.generate(self.spec)
        self.brief = prototype.export(self.spec, self.root, self.plan["sha256"])
        self.args = SimpleNamespace(action="codex", settings=Settings(), case=cli.EXAMPLE, brief=self.brief,
                                    repairs=1, timeout=30, max_tokens=50)
        self.out = self.root / "runs"
        self.ui_image = self.enterContext(patch.object(gate,"ui_image",return_value="sha256:"+"a"*64))
        self.enterContext(patch.object(pair,"inspect_image",side_effect=lambda image:image))
        self.enterContext(patch.object(cli.LocalScanners,"image",return_value="sha256:"+"b"*64))
        self.front = self.enterContext(patch.object(gate, "isolated_ui"))
        self.back = self.enterContext(patch.object(pair, "check",return_value=("PASS","")))
        self.model = self.enterContext(patch.object(cli.CodexAdapter, "generate"))
        self.source = {"index.html":self.files["index.html"]+"<!-- paired -->", "solution.py":"pass\n"}
        self.answer = json.dumps(self.source)
        self.usage = {"input_tokens":5,"output_tokens":10}
        self.model.return_value = self.answer, self.usage

    def task(self):
        return next(self.out.iterdir())

    def test_repair_import_and_resume(self):
        self.model.side_effect = [('{"acceptance.py":"pass"}',self.usage),(self.answer,self.usage)]
        self.assertEqual(cli.run(self.args, output=self.out),0)
        self.assertIn("index.html",self.model.call_args.args[0])
        self.assertIn("valid JSON",self.model.call_args.args[0])
        self.assertEqual(self.front.call_count,1)
        self.assertFalse(self.front.call_args.kwargs["script_only"])
        self.assertTrue(self.back.call_args.kwargs["docker"])
        task = self.task()
        self.assertFalse((task/"solution.py").exists())
        self.assertFalse((task/"index.html").exists())
        self.assertEqual(json.loads((task/"pair.json").read_bytes()), self.source)
        self.args.resume = task
        self.assertEqual(cli.run(self.args),0)
        self.assertEqual(self.model.call_count,2)
        with self.assertRaisesRegex(ValueError,"project flow"):
            cli.candidate_inputs(task,cli.EXAMPLE)
        repo = self.root / "repo"
        repo.mkdir()
        git(repo,"init","-qb","main")
        git(repo,"commit","--allow-empty","-qm","base")
        args = (repo,"main","module",self.spec,self.root)
        draft = project.export(*args,candidate=task)
        plan = json.loads((draft/"review.json").read_bytes())
        out = project.export(*args,plan["sha256"],candidate=task)
        with self.assertRaisesRegex(ValueError,"isolated"):
            browser.run(out,repo=repo)
        _, files = project.checked_project(out,repo,allow_generated=True)
        self.assertEqual(files["index.html"],self.source["index.html"])
        self.assertEqual(files["acceptance.py"], self.files["acceptance.py"])
        with self.assertRaisesRegex(ValueError,"brief"):
            project.export(repo,"main","module",dict(self.spec,title="Changed"),self.root,candidate=task)
        (task/"pair.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"changed"):
            cli.run(self.args)
        with self.assertRaises(ValueError):
            project.import_solution(task)

    def test_reject_draft_before_model(self):
        self.args.brief = prototype.export(self.spec,self.root)
        with self.assertRaises(ValueError):
            cli.run(self.args,output=self.out)
        self.model.assert_not_called()

    def test_failed_ui_repairs_both(self):
        self.front.side_effect = [subprocess.CalledProcessError(1, "hidden"),None]
        self.assertEqual(cli.run(self.args,output=self.out),0)
        self.assertIn("Browser acceptance failed", self.model.call_args.args[0])
        self.assertIn(self.answer, self.model.call_args.args[0])
        self.assertEqual(self.back.call_count,2)
        self.assertEqual(json.loads((self.task()/"report.json").read_bytes())["tokens"],30)

    def test_container_error_not_retried(self):
        self.front.side_effect = subprocess.CalledProcessError(125, "hidden")
        self.assertEqual(cli.run(self.args,output=self.out),1)
        self.model.assert_called_once()
        self.assertFalse((self.task()/"pair.json").exists())

    def test_format_and_image_locked(self):
        self.assertEqual(cli.run(self.args,output=self.out),0)
        self.args.resume = self.task()
        self.ui_image.return_value = "sha256:"+"c"*64
        with self.assertRaises(ValueError):
            cli.run(self.args)
        self.args.brief = None
        with self.assertRaises(ValueError):
            cli.run(self.args)
        self.model.assert_called_once()

    def test_invalid_shapes(self):
        for data in (b'{}',b'[]',b'{"index.html":"x","solution.py":"y","solution.py":"z"}',
                     json.dumps(dict(self.source,extra="x")).encode(),b"x"*1048577):
            with self.assertRaises(ValueError):
                pair.parse(data)

    def test_resume_during_ui_never_regenerates(self):
        self.front.side_effect = [KeyboardInterrupt,None]
        with self.assertRaises(KeyboardInterrupt):
            cli.run(self.args,output=self.out)
        self.args.resume = self.task()
        self.assertEqual(cli.run(self.args),0)
        self.assertEqual(self.model.call_count,1)
        self.assertEqual(self.front.call_count,2)
        self.assertEqual(json.loads((self.task()/"report.json").read_bytes())["tokens"],15)

    def test_interrupted_generation_not_repeated(self):
        self.model.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            cli.run(self.args,output=self.out)
        self.args.resume = self.task()
        self.assertEqual(cli.run(self.args),1)
        self.assertEqual(cli.run(self.args),1)
        self.model.assert_called_once()
        self.assertFalse((self.task()/"pair.json").exists())
        self.assertEqual(json.loads((self.task()/"report.json").read_bytes())["stop_reason"],
                         "generation_outcome_unknown")

    def test_form_contract_precedes_execution(self):
        wrong = self.source["index.html"].replace('type="tel"', 'type="text"')
        self.model.side_effect = [(json.dumps(dict(self.source, **{"index.html":wrong})), self.usage),
                                  (self.answer,self.usage)]
        self.assertEqual(cli.run(self.args,output=self.out),0)
        self.assertIn("required tel",self.model.call_args.args[0])
        self.assertEqual(self.front.call_count,1)
        self.assertEqual(self.back.call_count,1)

    def test_static_form_rejections(self):
        from harness.form_contract import validate
        validate(self.files)
        for before,after in (("maxlength=\"64\"","maxlength=\"100\""),("required",""),
                             ("<button>","<button disabled>"),("<h1>", "<h1>wrong"),
                             ("<form>","<form novalidate>"),("type=\"checkbox\"","type=\"checkbox\" checked"),
                             ("<script>","<script src=\"https://example.invalid\">"),
                             ("<label>", "<label for=\"missing\">"), ("<form>", "<form><input>"),
                             ("role=\"status\"", "role=\"alert\"")):
            html = self.files["index.html"].replace(before,after)
            with self.subTest(before=before), self.assertRaises(ValueError):
                validate({**self.files, "index.html":html})
