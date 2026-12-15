# ABOUTME: Exercise slab accounting without unloading a live kernel module.
# ABOUTME: Distinguish growth in active objects from growth in unused capacity.
from pathlib import Path
import subprocess
import tempfile
import unittest


class SlabComparison(unittest.TestCase):
    def compare(self, old, new):
        with tempfile.TemporaryDirectory() as root:
            files = [Path(root) / name for name in ("before", "after")]
            for path, rows in zip(files, (old, new)):
                path.write_text("slabinfo - version: 2.1\n# name active_objs num_objs objsize\n" + rows)
            script = Path(__file__).with_name("module_cycle_test.sh")
            return subprocess.run(["bash", script, "--compare-slabs", *files],
                                  capture_output=True, text=True)

    def test_idle_capacity(self):
        result = self.compare("foo 1 10 4096\n", "foo 1 1000 4096\n")
        self.assertEqual(result.returncode, 0, result)
        self.assertIn("0 bytes", result.stdout)

    def test_growth_cannot_be_cancelled(self):
        result = self.compare("a 999 999 4096\nb 1 1 4096\n",
                              "b 301 301 4096\na 0 999 4096\n")
        self.assertEqual(result.returncode, 1, result)
        self.assertIn("b 1228800 bytes", result.stdout)

    def test_missing_snapshot(self):
        self.assertEqual(self.compare("a 1 1 8\n", "").returncode, 2)

    def test_new_cache(self):
        self.assertEqual(self.compare("a 1 1 8\n", "a 1 1 8\nb 257 257 4096\n").returncode, 1)
