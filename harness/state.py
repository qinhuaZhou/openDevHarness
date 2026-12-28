"""Per-run SQLite checkpoints. Only the current lease owner may export files."""
import json
import os
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path


def atomic_write(path, data):
    tmp = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".tmp")
    stream = tmp.open("xb")
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def candidate_name(report, index=None):
    if report.get("format") == "registration-pair-v1":
        return "pair.json" if index is None else f"round-{index}.json"
    return "solution.py" if index is None else f"round-{index}.py"


class Checkpoint:
    def __init__(self, folder, ttl):
        self.folder = folder
        self.ttl = ttl
        self.owner = uuid.uuid4().hex
        self.path = folder / "checkpoint.sqlite"

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def __enter__(self):
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS state (
                id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT, expires REAL,
                revision INTEGER, report TEXT)""")
            db.execute("INSERT OR IGNORE INTO state VALUES(1, NULL, 0, 0, NULL)")
            now = time.time()
            changed = db.execute("""UPDATE state SET owner=?, expires=?, revision=revision+1
                                    WHERE expires<=?""", (self.owner, now + self.ttl, now))
            if not changed.rowcount:
                raise ValueError("Run has an active lease")
            self.revision, raw = db.execute("SELECT revision, report FROM state").fetchone()
            self.report = json.loads(raw) if raw else None
        return self

    def save(self, report, candidate=None):
        raw = json.dumps(report, ensure_ascii=False, indent=2)
        with self.transaction() as db:
            now = time.time()
            changed = db.execute("""UPDATE state SET report=?, revision=revision+1, expires=?
                                    WHERE owner=? AND revision=? AND expires>?""",
                                 (raw, now + self.ttl, self.owner, self.revision, now))
            if not changed.rowcount:
                raise ValueError("Lost checkpoint lease")
            if candidate is not None:
                index = len(report["rounds"]) - 1
                atomic_write(self.folder / candidate_name(report, index), candidate)
        self.revision += 1
        self.report = report
        # Export only committed state, under the same ownership check.
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM state WHERE owner=? AND revision=? AND expires>?",
                              (self.owner, self.revision, time.time())).fetchone():
                raise ValueError("Lost checkpoint lease")
            if report["status"] == "PASS":
                from hashlib import sha256
                last = report["rounds"][-1]
                data = (self.folder / candidate_name(report, last["attempt"])).read_bytes()
                if sha256(data).hexdigest() != last["sha256"]:
                    raise ValueError("Candidate changed")
                atomic_write(self.folder / candidate_name(report), data)
            atomic_write(self.folder / "report.json", raw.encode())

    def __exit__(self, *exc):
        with self.transaction() as db:
            db.execute("UPDATE state SET expires=0, owner=NULL WHERE owner=?", (self.owner,))


def evaluate(root: Path):
    if not root.is_dir():
        raise ValueError("Missing runs directory")
    groups = {}
    seen = set()
    excluded = 0
    for path in sorted(root.glob("*/report.json")):
        try:
            report = json.loads(path.read_bytes())
            task = report["task_id"]
            status = report["status"]
            agent = report["agent"]
            rounds = report["rounds"]
            if (report["schema_version"] != 1 or task != path.parent.name or task in seen
                    or status not in ("PASS", "BLOCKED", "ERROR")
                    or agent not in ("demo", "codex", "claude") or not isinstance(rounds, list)):
                raise ValueError
            first = rounds[0]["status"] if rounds else None
            if status == "PASS" and rounds[-1]["status"] != "PASS":
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            excluded += 1
            continue
        seen.add(task)
        counts = groups.setdefault(agent, dict(tasks=0, passed=0, first_pass=0,
                                               first_blocked=0, repaired=0, errors=0))
        counts["tasks"] += 1
        counts["passed"] += status == "PASS"
        counts["errors"] += status == "ERROR"
        counts["first_pass"] += first == "PASS"
        counts["first_blocked"] += first == "BLOCKED"
        counts["repaired"] += first == "BLOCKED" and status == "PASS"
    for counts in groups.values():
        counts["success_rate"] = counts["passed"] / counts["tasks"]
        counts["first_pass_rate"] = counts["first_pass"] / counts["tasks"]
        counts["repair_rate"] = (counts["repaired"] / counts["first_blocked"]
                                 if counts["first_blocked"] else None)
    return {"excluded": excluded, **groups}
