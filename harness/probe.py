"""Collect registration observations in the candidate container. No assertions here."""
import json
import sqlite3
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import solution


def observe(calls, concurrent=False):
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
        path = tmp.name
    try:
        solution.init(path)
        if concurrent:
            barrier = threading.Barrier(len(calls), timeout=4)

            def call(args):
                barrier.wait()
                return solution.register(path, *args)

            with ThreadPoolExecutor(len(calls)) as pool:
                results = list(pool.map(call, calls))
        else:
            results = [solution.register(path, *args) for args in calls]
        with closing(sqlite3.connect(path)) as db:
            rows = [[row[0] for row in db.execute(f"SELECT phone FROM {table} ORDER BY phone")]
                    for table in ("accounts", "events")]
        return [results, *rows]
    finally:
        Path(path).unlink(missing_ok=True)


if __name__ == "__main__":
    print(json.dumps([
        observe([("100", False), (" - ", True)]),
        observe([("101", True), ("102", True)]),
        observe([("60-123", True), ("60 123", True)], concurrent=True),
    ]))
