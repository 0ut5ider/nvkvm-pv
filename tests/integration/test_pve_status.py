# ABOUTME: Verify lease accounting across the private Proxmox transition.
# ABOUTME: Exercise fragmented allocations, stale locks and a reused inode number.
import unittest

from pve_status import check_leases, ranges


class PoolStatusTest(unittest.TestCase):
    def test_kernel_records_include_device_and_inode(self):
        records = """14: OFDLCK ADVISORY  WRITE -1 00:1c:50186 7168 9215
lock: 1: OFDLCK ADVISORY WRITE -1 00:1c:50186 3072 7167
20: OFDLCK ADVISORY WRITE -1 00:56:50186 0 3071
"""
        self.assertEqual(ranges(records, (0, 28, 50186)), [(3072, 7167), (7168, 9215)])

    def test_fragmented_fit(self):
        check_leases([(0, 1), (2, 5), (6, 7)], [(4, [(0, 1), (6, 7)]), (4, [(2, 5)])], 8)

    def test_stale_lease_prevents_idle(self):
        with self.assertRaises(RuntimeError):
            check_leases([(0, 1023)], [], 9216)

    def test_mismatch(self):
        for actual, expected in [
            ([(0, 3)], [(3, [(0, 3)])]),
            ([(0, 3)], [(4, [(1, 4)])]),
            ([(0, 3), (3, 4)], [(4, [(0, 3)]), (2, [(3, 4)])]),
            ([(0, 8)], [(9, [(0, 8)])]),
        ]:
            with self.subTest(actual=actual), self.assertRaises(RuntimeError):
                check_leases(actual, expected, 8)
