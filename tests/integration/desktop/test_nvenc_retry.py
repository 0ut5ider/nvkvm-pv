# ABOUTME: Test retry boundaries and decoded frame validation without GPU access.
# ABOUTME: Reject retries after output, timeouts, crashes and unrelated failures.
import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import nvenc_retry as retry


def result(rc, data=b"", error=retry.ERROR):
    return subprocess.CompletedProcess([], rc, data, error)


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.run = self.enterContext(patch.object(subprocess, "run"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_retry_same_input_and_decode(self):
        scores = b"".join(f"n:{i} psnr_avg:39.4\n".encode() for i in range(1, 61))
        self.run.side_effect = [result(171), result(0, b"video"), result(0, scores)]
        self.assertEqual(retry.trial(self.folder, 1), 2)
        a, b, decode = self.run.call_args_list
        self.assertEqual(a, b)
        self.assertEqual(decode.kwargs["input"], b"video")
        self.assertEqual((self.folder / "1-1.log").read_bytes(), retry.ERROR)

    def test_slow_error10_in_low_latency_mode(self):
        scores = b"".join(f"n:{i} psnr_avg:40\n".encode() for i in range(1, 61))
        self.run.side_effect = [result(244, error=retry.MEMORY_ERROR),
                                result(0, b"video"), result(0, scores)]
        with patch.object(retry.time, "monotonic", side_effect=[0, 10, 11, 12]):
            self.assertEqual(retry.trial(self.folder, 1, True), 2)
        first, second, _ = self.run.call_args_list
        self.assertEqual(first, second)
        self.assertEqual(first.args[0], retry.LOW_LATENCY)

    def test_error10_boundaries(self):
        for job, (mode, elapsed, data, rc) in enumerate([
                (False, 11, b"", 244), (True, 9.99, b"", 244),
                (True, 11, b"partial", 244), (True, 11, b"", -9)]):
            self.run.reset_mock()
            self.run.return_value = result(rc, data, retry.MEMORY_ERROR)
            with patch.object(retry.time, "monotonic", side_effect=[0, elapsed]):
                with self.assertRaises(RuntimeError):
                    retry.trial(self.folder, job, mode)
            self.assertEqual(self.run.call_count, 1)

    def test_no_third_attempt(self):
        self.run.return_value = result(171)
        with self.assertRaises(RuntimeError):
            retry.trial(self.folder, 1)
        self.assertEqual(self.run.call_count, 2)

    def test_no_retry(self):
        for job, value in enumerate([result(1, error=b"other"), result(171, b"partial"),
                                     result(-9), result(0), subprocess.TimeoutExpired([], 40)]):
            with self.subTest(job=job):
                self.run.reset_mock()
                self.run.side_effect = [value]
                with self.assertRaises((RuntimeError, ValueError, subprocess.TimeoutExpired)):
                    retry.trial(self.folder, job)
                self.assertEqual(self.run.call_count, 1)

    def test_bad_frames(self):
        for n, score in [(59, 40), (61, 40), (60, 20), (60, "nan")]:
            data = "".join(f"n:{i} psnr_avg:{score}\n" for i in range(1, n+1))
            self.run.return_value = result(0, data.encode())
            with self.assertRaises(ValueError):
                retry.verify(b"video")
