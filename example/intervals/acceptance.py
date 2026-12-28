import unittest

import solution


class Windows(unittest.TestCase):
    def test_union(self):
        data = [[4, 9], (-4, -1), (9, 10), (5, 7), (2, 6), (2, 6)]
        self.assertEqual(solution.merge_windows(data), [(-4, -1), (2, 10)])
        self.assertEqual(data, [[4, 9], (-4, -1), (9, 10), (5, 7), (2, 6), (2, 6)])

    def test_boundary(self):
        self.assertEqual(solution.merge_windows([]), [])
        self.assertEqual(solution.merge_windows([(-1, 0), (0, 1)]), [(-1, 1)])

    def test_invalid(self):
        for invalid in (None, (), "123", [None], [(2, 2)], [(3, 2)], [(1, 2, 3)],
                        [(True, 2)], [(0, False)], [(0, 1.0)], [("1", 2)], [(0, 1), []]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                solution.merge_windows(invalid)
