# ABOUTME: Check host GPU memory attribution against known QEMU owners.
# ABOUTME: Cover shared compute and graphics contexts and incomplete measurements.
import unittest

from pve_gpu import account, activity, Reading, UNKNOWN


class ActivityTest(unittest.TestCase):
    def test_newest_live_samples_remain_separate(self):
        live = {8: (10, 91), 9: (10, 12), 11: (20, 16), 12: (99, 1)}
        rows = [Reading(9, 130, 44), Reading(8, 124, 32), Reading(9, 121, 50),
                Reading(12, 122, 12)]
        result = activity({10: 1, 20: 2, 30: 3}, live, live, rows, 120, 140)
        self.assertEqual(result, {
            1: [{"pid": 8, "timestamp_us": 124, "sm_percent": 32},
                {"pid": 9, "timestamp_us": 130, "sm_percent": 44}],
            2: [{"pid": 11, "timestamp_us": None, "sm_percent": None}],
            3: [],
        })

    def test_stale_future_reused_and_exited_processes(self):
        before = {8: (10, 10), 9: (10, 12), 11: (10, 15), 12: (10, 16)}
        after = {8: (10, 10), 9: (10, 13), 11: (10, 15)}
        rows = [Reading(8, 120, 5), Reading(9, 123, 99), Reading(11, 141, 1),
                Reading(12, 128, 2)]
        result = activity({10: 1}, before, after, rows, 120, 140)
        self.assertEqual([p["pid"] for p in result[1]], [8, 9, 11])
        self.assertTrue(all(p["sm_percent"] is None for p in result[1]))

    def test_zero_is_distinct_from_unavailable(self):
        live = {1: (0, 1), 2: (1, 2)}
        rows = [Reading(1, 123, 0), Reading(2, 129, 2**32-1)]
        result = activity({1: 3}, live, live, rows, 120, 140)
        self.assertEqual([p["sm_percent"] for p in result[3]], [0, None])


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
