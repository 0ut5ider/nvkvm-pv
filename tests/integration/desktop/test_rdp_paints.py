# ABOUTME: Test timestamps and configuration checks in the Weston timing replay.
# ABOUTME: Reject overlapping work, codec switches and incomplete game traces.
import unittest

from rdp_paints import paints


class PaintTrace(unittest.TestCase):
    def setUp(self):
        self.keys = "".join(f"escape {n}\n" for n in range(12))
        self.row = "paint 100 110 115 120 123 rfx\n"

    def test_read(self):
        keys, rows = paints("startup\n" + self.keys + self.row)
        self.assertEqual(keys, list(range(12)))
        self.assertEqual(rows, [(100, 110, 115, 120, 123, "rfx")])

    def test_bad_capture(self):
        for log in (self.row, self.keys, self.keys + self.row*2,
                    self.keys + self.row.replace("110", "119"),
                    self.keys + self.row + "paint 130 140 145 150 234 nsc\n"):
            with self.subTest(log=log), self.assertRaises(ValueError):
                paints(log)
