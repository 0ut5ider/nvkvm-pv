# ABOUTME: Exercise sampler races when an FFmpeg thread exits during a proc read.
# ABOUTME: Keep unrelated errors visible to the operator.
from unittest import TestCase
from unittest.mock import patch

from nvenc_start import threads


class ThreadSampling(TestCase):
    def test_exit_during_read_preserves_other_threads(self):
        with patch("nvenc_start.Path") as path:
            task, live = path.return_value, path.return_value.__truediv__.return_value
            task.glob.return_value = [task, task, task]
            live.read_text.side_effect = [
                FileNotFoundError(), "ffmpeg", ProcessLookupError(),
                "encoder", "12 (encoder) R " + "0 " * 10 + "5 7", "0",
            ]
            task.name = "12"
            self.assertEqual(list(threads(1)), ["12/encoder/R/0/12"])

    def test_permissions_error_is_not_an_exit(self):
        with patch("nvenc_start.Path") as path:
            task = path.return_value
            task.glob.return_value = [task]
            task.__truediv__.return_value.read_text.side_effect = PermissionError()
            with self.assertRaises(PermissionError):
                list(threads(1))
