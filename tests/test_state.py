import json
import os
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from harness.__main__ import EXAMPLE, run
from harness.adapters import Settings
from harness.scratch import demo_directory
from harness.state import evaluate, Checkpoint


class Recovery(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(demo_directory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(root)
        self.args = SimpleNamespace(action="codex", settings=Settings(), case=EXAMPLE,
                                    repairs=1, timeout=10, max_tokens=None, resume=None)
        self.generate = self.enterContext(patch("harness.adapters.CodexAdapter.generate",
                                                 return_value=("pass", None)))
        self.check = self.enterContext(patch("harness.__main__.check", return_value=("PASS", "ok")))

    def folder(self):
        return next(Path("runs").iterdir())

    def report(self):
        return json.loads((self.folder() / "report.json").read_text(encoding="utf8"))

    def interrupt(self):
        self.check.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            run(self.args)
        self.check.side_effect = None
        self.args.resume = self.folder()

    def test_resume(self):
        self.interrupt()
        self.assertEqual(run(self.args), 0)
        self.assertEqual(run(self.args), 0)
        self.generate.assert_called_once()
        self.assertEqual(self.check.call_count, 2)
        report = self.report()
        self.assertEqual(report["rounds"][0]["usage_source"], "unknown")
        self.assertIsNone(report["cost"])

    def test_changed_policy_and_candidate(self):
        self.interrupt()
        self.args.repairs = 2
        with self.assertRaises(ValueError):
            run(self.args)
        self.args.repairs = 1
        (self.folder() / "round-0.py").write_text("changed")
        with self.assertRaises(ValueError):
            run(self.args)
        self.generate.assert_called_once()

    def test_changed_requirement(self):
        case = Path("case")
        case.mkdir()
        for name in ("requirement.md", "acceptance.py"):
            (case / name).write_bytes((EXAMPLE / name).read_bytes())
        self.args.case = case
        self.interrupt()
        (case / "requirement.md").write_text("changed")
        with self.assertRaises(ValueError):
            run(self.args)

    def test_unknown_generation(self):
        self.generate.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            run(self.args)
        self.args.resume = self.folder()
        self.assertEqual(run(self.args), 1)
        self.generate.assert_called_once()
        self.assertEqual(self.report()["status"], "ERROR")

    def test_budget(self):
        self.args.max_tokens = 5
        self.generate.return_value = ("pass", {"input_tokens": 3, "output_tokens": 2})
        self.check.return_value = ("BLOCKED", "failure")
        self.assertEqual(run(self.args), 1)
        self.generate.assert_called_once()
        self.assertEqual(self.report()["stop_reason"], "token_budget")

    def test_unknown_usage(self):
        self.args.max_tokens = 5
        self.assertEqual(run(self.args), 1)
        self.assertEqual(self.report()["stop_reason"], "unknown_usage")
        self.check.assert_not_called()

    def test_eval(self):
        self.check.side_effect = [("BLOCKED", "failure"), ("PASS", "ok")]
        run(self.args)
        metrics = evaluate(Path("runs"))["codex"]
        self.assertEqual(metrics["repair_rate"], 1)
        self.assertEqual(metrics["first_pass_rate"], 0)
        self.assertEqual(metrics["success_rate"], 1)
        self.assertTrue(self.report()["rounds"][1]["retry_reason"])

    def test_lease(self):
        root = Path.cwd()
        with Checkpoint(root, 60) as first:
            first.save({"status": "RUNNING"})
            with self.assertRaises(ValueError):
                with Checkpoint(root, 60):
                    self.fail()
            with sqlite3.connect("checkpoint.sqlite") as db:
                db.execute("UPDATE state SET expires=0")
            db.close()
            with Checkpoint(root, 60) as second:
                self.assertEqual(second.report["status"], "RUNNING")
                with self.assertRaises(ValueError):
                    first.save({"status": "PASS"})

    def test_partial_events(self):
        from harness.adapters import parse_usage
        events = [dict(type="turn.completed", usage=dict(input_tokens=2, output_tokens=1)),
                  dict(type="turn.completed", usage=dict(input_tokens=4))]
        usage = parse_usage(b"\n".join(json.dumps(item).encode() for item in events))
        self.assertEqual(usage, {"input_tokens": 6})

    def test_over_budget(self):
        self.args.max_tokens = 2
        self.generate.return_value = ("pass", {"input_tokens": 2, "output_tokens": 1})
        self.assertEqual(run(self.args), 1)
        self.assertEqual(self.report()["tokens"], 3)
        self.assertFalse((self.folder() / "solution.py").exists())
        self.check.assert_not_called()

    def test_completed_tamper(self):
        run(self.args)
        self.args.resume = self.folder()
        solution = self.folder() / "solution.py"
        solution.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            run(self.args)
        self.assertEqual(solution.read_bytes(), b"changed")

    def test_eval_exclusions(self):
        run(self.args)
        legacy = Path("runs/legacy")
        legacy.mkdir()
        (legacy / "report.json").write_text("{}")
        metrics = evaluate(Path("runs"))
        self.assertEqual(metrics["excluded"], 1)
        self.assertIsNone(metrics["codex"]["repair_rate"])
        self.assertEqual(metrics["codex"]["first_pass_rate"], 1)

    def test_changed_suite(self):
        case = Path("case")
        case.mkdir()
        for name in ("requirement.md", "acceptance.py"):
            (case / name).write_bytes((EXAMPLE / name).read_bytes())
        self.args.case = case
        self.interrupt()
        (case / "acceptance.py").write_text("pass")
        with self.assertRaises(ValueError):
            run(self.args)

    def test_process_exit_and_expired_lease(self):
        import subprocess
        import sys
        script = """
import os, sys
sys.path.insert(0, sys.argv[1])
from harness import __main__ as cli
cli.check = lambda *args: os._exit(42)
sys.argv = ["harness", "demo"]
cli.main()
"""
        child = subprocess.run([sys.executable, "-I", "-c", script, str(EXAMPLE.parent)],
                               timeout=30)
        self.assertEqual(child.returncode, 42)
        self.assertEqual(self.report()["phase"], "CHECKING")
        self.args.action = "demo"
        self.args.resume = self.folder()
        self.args.repairs = 3
        self.args.timeout = 180
        with self.assertRaisesRegex(ValueError, "active lease"):
            run(self.args)
        db = sqlite3.connect(self.folder() / "checkpoint.sqlite")
        try:
            with db:
                db.execute("UPDATE state SET expires=0")
        finally:
            db.close()
        self.assertEqual(run(self.args), 0)
        self.assertEqual(len(self.report()["rounds"]), 1)
        self.generate.assert_not_called()

    def test_publish_requirement(self):
        from harness.__main__ import publish
        run(self.args)
        case = Path("case")
        case.mkdir()
        (case / "acceptance.py").write_bytes((EXAMPLE / "acceptance.py").read_bytes())
        (case / "requirement.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "Requirement changed"):
            publish(self.folder(), "invalid", case)

    def test_ready_after_blocked_is_durable(self):
        self.generate.return_value = ("pass",{"input_tokens":1,"output_tokens":2})
        self.check.side_effect = [("BLOCKED","fix-me"), ("PASS","ok")]
        original = Checkpoint.save
        def interrupt(db, report, *args):
            original(db,report,*args)
            if report["phase"] == "READY":
                raise KeyboardInterrupt
        with patch.object(Checkpoint,"save",interrupt), self.assertRaises(KeyboardInterrupt):
            run(self.args)
        self.assertEqual(self.report()["phase"],"READY")
        self.args.resume = self.folder()
        self.assertEqual(run(self.args),0)
        self.assertEqual(self.generate.call_count,2)
        self.assertEqual(self.check.call_count,2)
        self.assertIn("fix-me",self.generate.call_args.args[0])
        self.assertEqual(self.report()["tokens"],6)

    def test_corrupt_progress_stops_before_retry(self):
        self.args.max_tokens = 10
        self.generate.return_value = ("pass",{"input_tokens":2,"output_tokens":2})
        self.interrupt()
        original = self.report()
        with sqlite3.connect(self.folder()/"checkpoint.sqlite") as db:
            for change in (dict(tokens=0),dict(tokens=True),dict(phase="READY"),
                           dict(phase="GENERATING"),dict(rounds=[]),dict(status="PASS")):
                with db:
                    db.execute("UPDATE state SET report=?",(json.dumps(dict(original,**change)),))
                with self.subTest(change=change),self.assertRaises(ValueError):
                    run(self.args)
        db.close()
        self.generate.assert_called_once()

    def test_private_atomic_temporary_file(self):
        from harness.state import atomic_write
        target = Path("report.json")
        old = Path("report.json.tmp")
        old.write_bytes(b"preserve")
        atomic_write(target,b"result")
        self.assertEqual(old.read_bytes(),b"preserve")
        self.assertEqual(target.read_bytes(),b"result")
        with patch.object(Path,"replace",side_effect=OSError("interrupted")),self.assertRaises(OSError):
            atomic_write(target,b"failed")
        self.assertEqual(target.read_bytes(),b"result")
        self.assertFalse(list(Path.cwd().glob(".report.json.*.tmp")))

    def test_repeated_failure_opt_in(self):
        self.args.stop_repeated = True
        self.args.repairs = 3
        self.check.side_effect = [("BLOCKED", "Ran 1 test in 0.437s"), ("BLOCKED","Ran 1 test in 1.304s")]
        self.assertEqual(run(self.args),1)
        self.assertEqual(self.generate.call_count,2)
        self.assertEqual(self.report()["stop_reason"], "repeated_failure")

    def test_different_source_not_same_failure(self):
        self.args.stop_repeated = True
        self.args.repairs = 2
        self.generate.side_effect = [("pass #1",None),("pass #2",None),("pass #3",None)]
        self.check.side_effect = [("BLOCKED", "same"),("BLOCKED", "same"),("PASS","ok")]
        self.assertEqual(run(self.args),0)
        self.assertEqual(self.generate.call_count,3)

    def test_deadline_prevents_extra_call(self):
        self.args.max_seconds = 3
        clock = [1]
        def generate(prompt, timeout):
            self.assertLessEqual(timeout, 3)
            clock[0] = 5
            return "pass",dict(input_tokens=3,output_tokens=4)
        self.generate.side_effect = generate
        with patch("harness.runtime.time.monotonic",side_effect=lambda:clock[0]):
            self.assertEqual(run(self.args),1)
        self.assertEqual(self.report()["stop_reason"],"time_budget")
        self.assertEqual(self.report()["tokens"],7)
        self.check.assert_not_called()

    def test_deadline_includes_interruption(self):
        self.args.max_seconds = 10
        self.interrupt()
        self.check.reset_mock()
        with patch("harness.runtime.time.time",return_value=self.report()["started_at"]+50):
            self.assertEqual(run(self.args),1)
        self.assertEqual(self.report()["stop_reason"],"time_budget")
        self.generate.assert_called_once()
        self.check.assert_not_called()

    def test_feedback_redacted_before_retry(self):
        secret = "private-value-long"
        self.check.side_effect = [("BLOCKED",f"{secret}\nAuthorization: Bearer example-private\n"
                                  "https://example:userpass@example.invalid/project\n"
                                  "api_key=abcdef1234"),("PASS","ok")]
        with patch.dict(os.environ,SONAR_TOKEN=secret):
            self.assertEqual(run(self.args),0)
        prompt = self.generate.call_args.args[0]
        raw = json.dumps(self.report())
        for value in (secret,"example-private","userpass","abcdef1234"):
            self.assertNotIn(value,prompt)
            self.assertNotIn(value,raw)
        self.assertIn("[redacted]",prompt)
