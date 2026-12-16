# ABOUTME: Test the game surface and viewer motion timing checks.
# ABOUTME: Exclude cursor traffic, state-only commits and partial play intervals.
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from warzone_comfy import intervals, submissions, viewer


class GameMotion(unittest.TestCase):
    def test_count_each_submitted_game_buffer_once(self):
        trace = """[10.000] -> xdg_wm_base#2.get_xdg_surface(new id xdg_surface#4, wl_surface#3)
[11.000] -> wl_surface#5.attach(wl_buffer#9, 0, 0)
[11.020] -> wl_surface#5.commit()
[12.000] -> wl_surface#3.attach(wl_buffer#8, 0, 0)
[12.500] -> wl_surface#3.commit()
[12.600] -> wl_surface#3.commit()
[13.000] -> wl_surface#3.attach(nil, 0, 0)
[13.100] -> wl_surface#3.commit()
"""
        trace += "".join(f"[{i}.000] wl_keyboard#7.key(1, 2, 1, 1)\n" for i in range(20, 32))
        times, keys = submissions(trace)
        self.assertEqual(times, [.0125])
        self.assertEqual(keys, [i/1000 for i in range(20, 32)])

    def test_clip_window(self):
        self.assertEqual(intervals([1, 3, 3.25, 5.9, 6], 2), [250])
        with self.assertRaisesRegex(ValueError, "no measurable"):
            intervals([1, 3, 6], 2)

    def test_repeated_screen(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "events1.tsv").write_text("".join(
                f"frame {i} 1 80 80 playing\n" for i in range(4)))
            motion = root / "motion1.tsv"
            motion.write_text("0 10\n1 10\n2 20\n3 20\n")
            self.assertEqual(viewer(root, 1)[2], [2.0])
            motion.write_text("0 10\n2 20\n3 20\n")
            with self.assertRaisesRegex(ValueError, "missing viewer"):
                viewer(root, 1)
