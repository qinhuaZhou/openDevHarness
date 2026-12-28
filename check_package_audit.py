"""Workspace tests for audit_package, outside the source ZIP."""
from copy import deepcopy
from io import BytesIO
import unittest
import zipfile

from audit_package import dependencies, validate_results


class AuditTests(unittest.TestCase):
    groups = [(["tests.test_a"], 1), (["tests.test_b"], 2)]

    def setUp(self):
        self.report = dict(sha256="abc", passed=True, tests=3, groups=[
            dict(modules=names, tests=n, expected=n, rebuilt=True, exit_code=0, passed=True)
            for names, n in reversed(self.groups)])

    def check(self):
        return validate_results(self.report, "abc", self.groups)

    def test_complete_in_any_order(self):
        self.assertEqual(self.check(), 3)

    def test_unrelated_or_incomplete(self):
        for change in (dict(sha256="def"), dict(passed=1), dict(tests=4),
                       dict(groups=self.report["groups"][:1]), dict(groups=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_results({**self.report, **change}, "abc", self.groups)

    def test_duplicate(self):
        self.report["groups"].append(self.report["groups"][0])
        with self.assertRaises(ValueError):
            self.check()

    def test_invalid_group(self):
        for change in (dict(rebuilt=False), dict(exit_code=False), dict(passed=False),
                       dict(tests=True), dict(expected=2), dict(modules=[{}])):
            report = deepcopy(self.report)
            report["groups"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_results(report, "abc", self.groups)

    def test_inventory_without_running_sources(self):
        data = BytesIO()
        with zipfile.ZipFile(data, "w") as package:
            package.writestr("demo.py", "import os, custom.lib\nfrom . import local\n"
                             "from solution import solve\nraise RuntimeError()")
            package.writestr("demo.cjs", "require('node:vm'); require( \"custom\" )")
        self.assertEqual(dependencies(data.getvalue()), dict(
            python_stdlib=["os"], python_local=["solution"], python_unclassified=["custom"],
            node_requires=["custom", "node:vm"]))
