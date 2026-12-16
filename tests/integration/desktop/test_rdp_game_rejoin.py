# ABOUTME: Exercise timing and classification checks for remote game menus.
# ABOUTME: Reject a lost response even when earlier frames showed a change.
import unittest

from rdp_game_rejoin import responses


class MenuResponse(unittest.TestCase):
    def setUp(self):
        self.log = """frame 1.8 10.8 85 55 playing
frame 1.9 10.9 85 55 playing
frame 1.95 10.95 85 55 playing
key 2 11 2
frame 2.1 11.1 68 48 transition
frame 2.2 11.2 55 42 paused
frame 2.3 11.3 55 42 paused
frame 2.4 11.4 55 42 paused
frame 3.7 12.7 55 42 paused"""

    def test_timing(self):
        self.assertEqual(responses(self.log, [2]), ([200.0], 10.8, 12.7))

    def test_bad_samples(self):
        for log in (self.log.replace("12.7 55 42 paused", "12.7 85 55 playing"),
                    self.log.replace("11.3 55 42 paused", "11.3 68 48 transition"),
                    self.log.replace("85 55 playing", "55 42 playing"),
                    self.log.replace("key 2 11 2", "key 2 11 4")):
            with self.subTest(log=log), self.assertRaises(ValueError):
                responses(log, [2])
