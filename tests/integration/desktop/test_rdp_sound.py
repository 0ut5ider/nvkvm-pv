# ABOUTME: Check tone discrimination and the internal silence threshold.
# ABOUTME: Distinguish playback dropouts from quiet connection boundaries.
from array import array
from math import sin, tau
import unittest
from unittest.mock import Mock

from rdp_sound import analyze, BLOCK, quality, RATE


class StereoTest(unittest.TestCase):
    def test_channel_frequency(self):
        tone = [round(4915*sin(tau*440*i/RATE)) for i in range(BLOCK)]
        self.assertEqual(quality(tone, 440), 1)
        self.assertEqual(quality(tone, 880), 0)
        self.assertEqual(quality([0]*BLOCK, 440), 0)
        wrapped = [x+32768 if x < 0 else x-32768 for x in tone]
        self.assertEqual(quality(wrapped, 440), 0)

    def test_gap(self):
        path = Mock()
        chunk = array("h", [257, 514]*500).tobytes()
        silence = bytes(1920)
        for gap, count in ((silence, 1), (silence[:-4], 0)):
            path.read_bytes.return_value = silence+chunk+gap+chunk+silence
            with unittest.mock.patch("builtins.print"):
                self.assertEqual(len(analyze(path)[2]), count)
        path.read_bytes.return_value = chunk[:-1]
        with self.assertRaises(ValueError):
            analyze(path)
