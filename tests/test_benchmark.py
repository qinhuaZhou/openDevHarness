import json
from pathlib import Path
import unittest
from unittest.mock import patch

from harness import benchmark as bench
from harness.scratch import demo_directory


class Benchmark(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(demo_directory())).resolve()
        self.models = {"codex": "model-one", "claude": "model-two"}

    def test_blind_paired_and_errors(self):
        image = "sha256:" + "1"*64
        order = []
        def execute(root, args):
            order.append(args.action)
            self.assertEqual(args.max_tokens, 100)
            self.assertEqual(args.image, image)
            if args.action == "codex":
                raise ValueError("private details")
            return dict(first="BLOCKED", status="PASS", attempts=2, tokens=41)
        with patch.object(bench, "diagnose", return_value={"ready": True}), \
                patch.object(bench.LocalScanners, "image", return_value=image), \
                patch.object(bench, "evaluate_one", side_effect=execute):
            path, report = bench.run(self.root, models=self.models, max_tokens=100)
        self.assertEqual(order[:4], order[:4][::-1])
        self.assertEqual(order[:2], order[4:])
        self.assertNotEqual(order[0], order[1])
        raw = path.read_text()
        self.assertEqual(report, json.loads(raw))
        for secret in ("model-one", "model-two", "codex", "claude", "private details"):
            self.assertNotIn(secret, raw)
        mapping = json.loads((path.parent / "private/key.json").read_bytes())["agents"]
        for label, agent in mapping.items():
            stats = report["summary"][label]
            self.assertEqual(stats["tasks"], 3)
            if agent == "codex":
                self.assertEqual(stats["errors"], 3)
                self.assertEqual(stats["success_rate"], 0)
                self.assertIsNone(stats["tokens"])
            else:
                self.assertEqual(stats["tokens"], 123)
                self.assertEqual(stats["repair_rate"], 1)

    def test_offline_fixture_and_budget(self):
        with patch.object(bench.cli, "run") as model:
            _, result = bench.run(self.root, repairs=0)
            self.assertEqual(result["summary"]["fixture"]["passed"], 0)
            self.assertTrue(result["complete"])
            model.assert_not_called()

    def test_mismatch(self):
        with patch.dict(bench.CASES, {"registration": ("bad",)*4}), \
                patch.object(bench, "check") as check:
            with self.assertRaisesRegex(ValueError, "changed"):
                bench.run(self.root)
            check.assert_not_called()

    def test_preflight_before_calls(self):
        with patch.object(bench, "diagnose", side_effect=[{"ready":True}, {"ready":False}]), \
                patch.object(bench.cli, "run") as call:
            with self.assertRaisesRegex(ValueError, "Preflight"):
                bench.run(self.root, models=self.models)
            call.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_adapter_wiring(self):
        image = "sha256:" + "1"*64
        reply = ("pass", {"input_tokens":1, "output_tokens":2})
        with patch.object(bench, "diagnose", return_value={"ready": True}), \
                patch.object(bench.LocalScanners, "image", return_value=image), \
                patch.object(bench.cli.ClaudeAdapter, "generate", return_value=reply) as claude, \
                patch.object(bench.cli.CodexAdapter, "generate", return_value=reply) as codex, \
                patch.object(bench.cli, "check", return_value=("PASS", "")) as check:
            path, report = bench.run(self.root, models=self.models)
        self.assertEqual(claude.call_args_list, codex.call_args_list)
        self.assertEqual(len(claude.call_args_list), 3)
        self.assertEqual(len(list(path.parent.glob("private/*/*/*/report.json"))), 6)
        self.assertTrue(all(c.kwargs["image"] == image and c.args[2] for c in check.call_args_list))
        for row in report["summary"].values():
            self.assertEqual(row["tokens"], 9)
            self.assertEqual(row["first_pass_rate"], 1)
