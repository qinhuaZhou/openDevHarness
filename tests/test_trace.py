import json
from pathlib import Path
import unittest

from harness import trace
from harness.scratch import demo_directory


class Export(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(demo_directory()))
        self.folder = root / "abc123456789"
        self.folder.mkdir()
        self.data = dict(schema_version=1, task_id=self.folder.name, agent="demo", phase="DONE",
                         started_at=1234.125, elapsed_s=2.1, tokens=None, status="PASS",
                         rounds=[dict(round_id=self.folder.name+":"+str(i), attempt=i, status=status,
                                      started_at=1234.125+i, elapsed_s=1, feedback="PRIVATE")
                                 for i,status in enumerate(("BLOCKED", "PASS"))])

    def write(self):
        (self.folder/"report.json").write_text(json.dumps(self.data))
        return trace.export(self.folder).read_bytes()

    def test_otlp(self):
        first = self.write()
        self.assertEqual(first, self.write())
        self.assertNotIn(b"PRIVATE", first)
        self.assertNotIn(b"odh.tokens", first)
        spans = json.loads(first)["resourceSpans"][0]["scopeSpans"][0]["spans"]
        root, blocked, passed = spans
        self.assertEqual(root["startTimeUnixNano"], "1234125000000")
        self.assertEqual(root["endTimeUnixNano"], "1236225000000")
        self.assertEqual(len({s["spanId"] for s in spans}), 3)
        self.assertEqual(len({s["traceId"] for s in spans}), 1)
        for child in (blocked, passed):
            self.assertEqual(child["parentSpanId"], root["spanId"])
        self.assertEqual(blocked["status"]["code"], 2)
        self.assertEqual(passed["status"]["code"], 1)

    def test_reject_invalid(self):
        for key, value in (("tokens","private"),("tokens",True),("started_at",-1),
                           ("agent","unknown"),("phase","READY"),("task_id","other"),("status","ERROR")):
            old = self.data[key]
            self.data[key] = value
            with self.assertRaises(ValueError):
                self.write()
            self.data[key] = old
        self.data["rounds"][0]["attempt"] = 1
        with self.assertRaises(ValueError):
            self.write()
        self.assertFalse((self.folder/"trace.json").exists())

    def test_invalid_timeline(self):
        for key, value in (("started_at",1234), ("started_at",1235), ("elapsed_s",2), ("attempt",True)):
            item = self.data["rounds"][1]
            old = item[key]
            item[key] = value
            with self.assertRaises(ValueError):
                self.write()
            item[key] = old
        self.data["rounds"][0]["elapsed_s"] = 1.0004
        self.write()

