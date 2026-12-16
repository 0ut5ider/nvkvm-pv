# ABOUTME: Check host GPU memory attribution against known QEMU owners.
# ABOUTME: Cover shared compute and graphics contexts and incomplete measurements.
import unittest

from pve_gpu import account, UNKNOWN


class AccountingTest(unittest.TestCase):
    def test_multiple_children_and_idle_peer(self):
        guests, other = account({100: 1, 200: 2}, {9: 100, 10: 100, 11: 300},
                                [(9, 12), (10, 8), (11, 22)], [(9, 12)])
        self.assertEqual(guests, {1: 20, 2: 0})
        self.assertEqual(other, 22)

    def test_graphics_and_direct_owner(self):
        guests, other = account({100: 1}, {100: 0, 9: 100}, [], [(100, 6), (9, 8)])
        self.assertEqual((guests, other), ({1: 14}, 0))

    def test_reject_unknown_bytes_or_unstable_snapshot(self):
        for before, after in [([(9, UNKNOWN)], []), ([(9, 12)], [(9, 13)]),
                              ([(9, 12)], [(10, 14)])]:
            with self.subTest(before=before, after=after), self.assertRaises(RuntimeError):
                account({100: 1}, {9: 100}, before, after)
