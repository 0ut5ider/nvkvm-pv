# ABOUTME: Check the clock bounds used to attribute viewer input to one AI job.
# ABOUTME: Reject ambiguous samples at job boundaries and inconsistent clocks.
import unittest

from rdp_comfy import inputs, summary, within


class InputTiming(unittest.TestCase):
    def test_session_inside_one_prompt(self):
        self.assertTrue(within(1.2, 1.3, (.2, .3), [(1, 2)], (.1, .2)))

    def test_uncertain_start_or_end_excluded(self):
        self.assertFalse(within(1.1, 1.4, (0, .1), [(1, 2)], (0, .2)))
        self.assertFalse(within(1.5, 1.9, (0, .2), [(1, 2)], (0, .1)))

    def test_two_prompts_do_not_cover_one_event(self):
        self.assertFalse(within(1.9, 2.1, (0, 0), [(1, 2), (2, 3)], (0, 0)))

    def test_nearest_rank(self):
        self.assertEqual(summary(list(range(1, 21))), [10.5, 19, 20])

    def test_clock_jump(self):
        bad = "event 1 10000000 11000000\n1 35.0\n" * 90
        with self.assertRaisesRegex(ValueError, "clocks"):
            list(inputs(bad))
