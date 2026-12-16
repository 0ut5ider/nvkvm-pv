# ABOUTME: Check that a reconnect matches a unique continuous section of video.
# ABOUTME: Reject missing, reordered and ambiguous source frames.
import unittest

from stream_join import locate


class MatchFrames(unittest.TestCase):
    def test_repeat_in_scene(self):
        self.assertEqual(locate(list("abcdabce"), list("abce")), 4)

    def test_bad_sequences(self):
        for frames in ("abc", "abde", "acbd", "abcf"):
            with self.subTest(frames=frames), self.assertRaises(ValueError):
                locate(list("abcdabce"), list(frames))
