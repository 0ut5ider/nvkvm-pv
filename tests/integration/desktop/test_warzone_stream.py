# ABOUTME: Check full-stream comparisons for live Warzone hardware decoding.
# ABOUTME: Reject a missing tail or changed frame even when FFmpeg exited normally.
import unittest

from warzone_stream import sequence, verify_frames


class LiveStream(unittest.TestCase):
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
        with self.assertRaisesRegex(ValueError, "incomplete"):
            verify_frames(raw, recorded, rows[:-1], 3)
        with self.assertRaisesRegex(ValueError, "differ"):
            verify_frames(raw, recorded, rows[::-1], 3)
        with self.assertRaisesRegex(ValueError, "sender"):
            verify_frames(raw[1:], recorded, rows, 3)
