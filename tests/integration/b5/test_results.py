# ABOUTME: Reject partial GPU runs and probes that return success without doing work.
# ABOUTME: Exercise the acceptance checks without a live guest.
import unittest
from results import require_work, require_suite


class ResultsTest(unittest.TestCase):
    def test_graphics_with_pixels(self):
        output = ("[egl] renderer: NVIDIA\nCHECK egl_gl_Mtri_s ok\n"
                  "PASS OpenCL 65536 words verified\ndirect 32/32\npack buffer 32/32\n")
        require_work("graphics", output, pixels=True)
        for bad in ("direct 32/32", "pack buffer 32/32", "CHECK egl_gl_Mtri_s ok"):
            with self.assertRaises(ValueError):
                require_work("graphics", output.replace(bad, ""), pixels=True)
        with self.assertRaises(ValueError):
            require_work("graphics", output + "direct 32/32\n", pixels=True)

    def test_bidirectional_prefetch(self):
        require_work("prefetch", "mode=both bytes=16777216 base=0x1000 rounds=100\npass=100 verified\n")

    def test_device_only_is_not_prefetch(self):
        with self.assertRaises(ValueError):
            require_work("prefetch", "mode=device bytes=16777216 base=0x1000 rounds=100\npass=100 verified\n")

    def test_egl_exit_zero_without_device(self):
        with self.assertRaises(ValueError):
            require_work("graphics", "CHECK egl_gl_Mtri_s FAIL\n[egl] no EGL devices\n")

    def test_lost_worker(self):
        with self.assertRaises(ValueError):
            require_work("compute", "")

    def test_partial_readback(self):
        with self.assertRaises(ValueError):
            require_work("compute", "pass=1 verified\npass=2 verified\n")

    def test_verified_readback(self):
        require_work("compute", "pass=100 verified\n")

    def test_early_complete(self):
        with self.assertRaises(ValueError):
            require_suite("START gpu\nEND gpu rc=0\nCOMPLETE\n")

    def test_no_cpu_graphics_fallback(self):
        output = ("PASS OpenCL 65536 words verified\nCHECK egl_gl_Mtri_s ok\n"
                  "[egl] renderer: llvmpipe\n")
        with self.assertRaises(ValueError):
            require_work("graphics", output)

    def test_missing_prefetch(self):
        with self.assertRaises(ValueError):
            require_work("video", "MD5=53132447d2baa09dca743913a0beadb9\n")

    def test_mixed_success_and_failure(self):
        with self.assertRaises(ValueError):
            require_work("compute", "pass=100 verified\nFAIL\n")
