# ABOUTME: Check that encoding spans local playback despite guest clock uncertainty.
# ABOUTME: Reject incomplete peer work and gaps in progress reports.
import unittest

from local_playback import check_encoder


class EncoderOverlap(unittest.TestCase):
    def test_progress_messages_without_frames(self):
        trace = "1 frame=1\n2 frame=1\n3 frame=1\n4 frame=3600"
        with self.assertRaisesRegex(ValueError, "stalled at frame 1"):
            check_encoder(trace, 1.5, 3.5, (0, .1), (0, .1))

    def test_continuous_peer(self):
        trace = "1 frame=1\n2 frame=60\n3 frame=3600"
        check_encoder(trace, 1.5, 2.5, (0, .1), (0, .1))
        with self.assertRaisesRegex(ValueError, "partial"):
            check_encoder(trace, 1.5, 2.5, (0, .6), (0, .1))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            check_encoder(trace[:-1], 1.5, 2.5, (0, .1), (0, .1))
        with self.assertRaisesRegex(ValueError, "gap"):
            check_encoder(trace.replace("2 frame=60\n", ""), 1.5, 2.5, (0, .1), (0, .1))
