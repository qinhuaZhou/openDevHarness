import unittest

import solution


class Ledger(unittest.TestCase):
    def test_idempotence(self):
        events = [["1", "a", 3], ("2", "b", -1), ("1", "a", 3), ("3", "a", -3)]
        for _ in range(2):
            self.assertEqual(solution.balances(events), {"a": 0, "b": -1})
        self.assertEqual(len(events), 4)
        self.assertEqual(solution.balances([]), {})

    def test_conflict(self):
        for change in (("1", "b", 0), ("1", "a", 1)):
            with self.assertRaises(ValueError):
                solution.balances([("1", "a", 0), change])

    def test_invalid(self):
        for bad in (None, (), [None], [("1", "a")], [("1", "", 0)], [("", "a", 1)],
                    [(2, "a", 1)], [("1", "a", True)], [("1", "a", 2.0)]):
            with self.assertRaises(ValueError):
                solution.balances(bad)
