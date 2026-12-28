import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from harness.gate import check

CASE = b"import unittest\nclass Case(unittest.TestCase):\n    def test_one(self): "


class Gate(unittest.TestCase):
    def test_rejections(self):
        for suite in (b"print('Ran 1 test\\nOK')", b"pass", b"raise SystemExit(0)",
                      CASE + b"self.fail()", CASE + b"1/0", CASE + b"self.skipTest('skip')",
                      CASE + b"pass\n    @unittest.expectedFailure\n    def test_two(self): self.fail()",
                      CASE + b"pass\n    @unittest.expectedFailure\n    def test_two(self): pass"):
            with self.subTest(suite=suite):
                self.assertNotEqual(check("pass", suite, False)[0], "PASS")

    def test_bytes(self):
        for source in ("# 中文\r\npass\r\n", "pass\n"):
            suite = b"from pathlib import Path\n" + CASE + (
                f"self.assertEqual(Path('solution.py').read_bytes(), {source.encode()!r})"
            ).encode()
            self.assertEqual(check(source, suite, False)[0], "PASS")

    def test_transport(self):
        with patch("harness.gate.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"Ran 1 test\nOK", b"")
            self.assertNotEqual(check("pass", CASE + b"pass", False)[0], "PASS")
            run.side_effect = subprocess.TimeoutExpired([], 25)
            self.assertEqual(check("pass", CASE + b"pass", False)[0], "ERROR")

    def test_invalid_reports(self):
        from harness.gate import valid_result
        import json
        counts = dict(planned=1, ran=1, passed=1, failures=0, errors=0, skipped=0,
                      expectedFailures=0, unexpectedSuccesses=0)
        for change in (dict(ran=True), dict(planned=2), dict(errors=1), dict(passed=-1)):
            record = b"ODH_RESULT_test=" + json.dumps(counts | change).encode()
            self.assertFalse(valid_result(record, "test"))
        self.assertFalse(valid_result(b"ODH_RESULT_test={", "test"))

    def test_launch(self):
        from harness.scratch import demo_directory
        root = Path(__file__).resolve().parents[1]
        with demo_directory() as tmp:
            work = Path(tmp) / "中文 路径"
            work.mkdir()
            archive = work / "应用.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                for path in [root / "__main__.py", *root.glob("harness/*.py"),
                             *root.glob("example/*.py"), root / "example/requirement.md"]:
                    bundle.write(path, path.relative_to(root))
            for entry in (root, archive):
                with self.subTest(entry=entry):
                    proc = subprocess.run([sys.executable, str(entry), "demo"], cwd=work,
                                          capture_output=True, timeout=60)
                    self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
                    self.assertIn(b"Round 0: BLOCKED", proc.stdout)
                    self.assertIn(b"Round 1: PASS", proc.stdout)
