# ABOUTME: Exercise queue sample identity and timing checks without GPU hardware.
# ABOUTME: Preserve stalls as measurements and reject mismatched evidence.
import unittest

from encoder_status import page_changes, queue_positions


class SystemPage(unittest.TestCase):
    log = """PAGE 101 2a 14 16
WORDS map 101 2a 14 16 0 0 1024 0
WORDS next 101 2a 14 16 1 1 0 0"""

    def read(self, text):
        return page_changes(text, "RM89 0.8 101 c038464e 2a 14".split(),
                            "RM89 1.0 101 c0404657 2a 16".split())

    def test_page_outcomes(self):
        self.assertEqual(self.read(self.log), "1 changed, words 0..0")
        self.assertEqual(self.read(self.log.replace("1 1 0 0", "0 0 1024 0")), "unchanged")

    def test_invalid_page_evidence(self):
        for before, after in [("PAGE", "missing"), ("14 16", "14 15"), ("next", "map"),
                              ("1 1 0 0", "1 2 0 1"), ("1 1 0 0", "1 1 1024 1024"),
                              ("1 1 0 0", "1 1 0 5"), ("0 0 1024 0", "1 0 1024 0")]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                self.read(self.log.replace(before, after))


class QueuePositions(unittest.TestCase):
    log = """CHANNEL 101 2a 14 0
MAP 101 2a 14 0
BOUND 101 2a 14 4096 0
FIFO map 1.00002 101 2a 14 c0404657 0 0
FIFO next 11.00003 101 2a 14 c020464f 2 0"""

    def read(self, text):
        return queue_positions(text, "RM89 0.8 101 c038464e 2a 14".split(),
                               "RM89 1.0 101 c0404657 2a 16".split(),
                               1.0, 11.00005, "c020464f")

    def test_queue_outcomes(self):
        self.assertEqual(self.read(self.log), (0, 0, 2, 0))
        self.assertEqual(self.read(self.log.replace("2 0", "2 2")), (0, 0, 2, 2))

    def test_unmatched_snapshots(self):
        for before, after in [("BOUND", "missing"), ("101 2a 14", "102 2a 14"),
                              ("14 4096", "16 4096"), ("c020464f", "c030462b"),
                              ("11.00003", "11.001"), ("1.00002", "0.999")]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                self.read(self.log.replace(before, after))
