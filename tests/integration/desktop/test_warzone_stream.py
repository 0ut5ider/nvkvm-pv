# ABOUTME: Check full-stream comparisons for live Warzone hardware decoding.
# ABOUTME: Reject a missing tail or changed frame even when FFmpeg exited normally.
import unittest

from warzone_stream import pauses, screen_changes, sequence, verify_frames


class LiveStream(unittest.TestCase):
    def test_trace_pauses(self):
        rows = [f"{i/2} 0 {count} 8 0" for i, count in enumerate([1, 2, 2, 2, 3, 3, 3])]
        self.assertEqual(pauses(rows), [(.5, 1.5), (2, 3)])
        with self.assertRaisesRegex(ValueError, "missing trace"):
            pauses(rows[:1] + rows[3:])
        with self.assertRaisesRegex(ValueError, "reset"):
            pauses(rows + ["3.5 0 2 8 0"])

    def test_screen_samples(self):
        rows = [(str(t), "58", "36", str(i)) for i, t in enumerate([.1, 2, 3, 37])]
        _, ticks, changes = screen_changes(rows, [1])
        self.assertEqual(ticks, [.1, 2, 3, 37])
        self.assertEqual(changes, [2, 3, 37])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            screen_changes(rows[:-1], [1])
        with self.assertRaisesRegex(ValueError, "timing"):
            screen_changes(rows[::-1], [1])
        with self.assertRaisesRegex(ValueError, "motion"):
            screen_changes([(*row[:3], "123") for row in rows], [1])

    def test_pan_keys(self):
        keys = sequence(True)
        self.assertEqual(len(keys), 96)
        self.assertEqual([e for e in keys if e[1] == 65307], sequence(False))
        self.assertTrue(all(a[0] < b[0] for a, b in zip(keys, keys[1:])))

    def test_full_stream_required(self):
        raw = ["0x12345678"] * 3
        recorded = [c*32 for c in "abc"]
        rows = [[i, 0, 0, 0, digest] for i, digest in enumerate(recorded)]
        verify_frames(raw, recorded, rows, 3)
        verify_frames(None, recorded, rows, 3)
        with self.assertRaisesRegex(ValueError, "differ"):
            verify_frames(None, recorded, rows[::-1], 3)
        with self.assertRaisesRegex(ValueError, "sender"):
            verify_frames(None, recorded[:-1], rows, 3)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            verify_frames(raw, recorded, rows[:-1], 3)
        with self.assertRaisesRegex(ValueError, "differ"):
            verify_frames(raw, recorded, rows[::-1], 3)
        with self.assertRaisesRegex(ValueError, "sender"):
            verify_frames(raw[1:], recorded, rows, 3)
