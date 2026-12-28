"""Standalone unittest worker copied into the verification directory."""
import json
import sys
import unittest
from pathlib import Path


class Result(unittest.TextTestResult):
    completed = 0

    def addSuccess(self, test):
        super().addSuccess(test)
        self.completed += 1


def main(project=False):
    token = sys.argv.pop()
    if project:
        sys.path.insert(0, "/app")
        suite = unittest.defaultTestLoader.discover("/app", pattern="test*.py")
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import acceptance
        suite = unittest.defaultTestLoader.loadTestsFromModule(acceptance)
    planned = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
    counts = dict(planned=planned, ran=result.testsRun, passed=result.completed)
    for key in ("failures", "errors", "skipped", "expectedFailures", "unexpectedSuccesses"):
        counts[key] = len(getattr(result, key))
    print(f"\nODH_RESULT_{token}=" + json.dumps(counts), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:2] == ["--project"])
