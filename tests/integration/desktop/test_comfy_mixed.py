# ABOUTME: Test the alignment of host CPU and GPU samples with the desktop run.
# ABOUTME: Check time gaps and encoder activity before accepting a measurement.
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from comfy_mixed import usage


class HostSamples(unittest.TestCase):
    def measure(self, times, video=True):
        with TemporaryDirectory() as folder:
            host = Path(folder)
            rows = [f"{t} 1755 1545 1 2 1000 {50*i} {2500*i} {25*i} {5*i} {10*i}"
                    for i, t in enumerate(times)]
            (host / "samples").write_text("\n".join(rows))
            return usage(host, 0, 1, video)

    def test_exclude_boundary_samples(self):
        self.assertEqual(self.measure([0, .25, .5, .75, 1]),
                         (.5, 1755, [2, 1, .2, .4], 1))

    def test_missing_sample(self):
        with self.assertRaisesRegex(ValueError, "sample gap"):
            self.measure([.25, .75])

    def test_unexpected_encoder(self):
        with self.assertRaisesRegex(ValueError, "encoder"):
            self.measure([.25, .5, .75], video=False)
