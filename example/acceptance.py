import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import solution


class Register(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as db:
            self.path = db.name
        self.addCleanup(Path(self.path).unlink, missing_ok=True)
        solution.init(self.path)

    def records(self, expected):
        with closing(sqlite3.connect(self.path)) as db:
            for table in ("accounts", "events"):
                with self.subTest(table=table):
                    rows = db.execute(f"SELECT phone FROM {table} ORDER BY phone")
                    self.assertEqual([r[0] for r in rows], expected)

    def test_reject(self):
        self.assertIs(solution.register(self.path, "100", False), False)
        self.assertIs(solution.register(self.path, " - ", True), False)
        self.records([])

    def test_two_users(self):
        for number in ("101", "102"):
            self.assertIs(solution.register(self.path, number, True), True)
        self.records(["101", "102"])

    def test_concurrent(self):
        barrier = threading.Barrier(2, timeout=4)

        def signup(phone):
            barrier.wait()
            return solution.register(self.path, phone, True)

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(signup, ["60-123", "60 123"]))
        self.records(["60123"])
        self.assertCountEqual(results, [True, False])


if __name__ == "__main__":
    unittest.main(verbosity=2)
