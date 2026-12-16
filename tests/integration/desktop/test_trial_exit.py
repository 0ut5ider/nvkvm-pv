# ABOUTME: Check that a trial passes only when its launcher reported every failure.
# ABOUTME: A shell pipeline without pipefail hides the exit status of its producer.
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from trial_exit import require_trial_exit


def trial(files):
    directory = TemporaryDirectory()
    for name, text in files.items():
        (Path(directory.name) / name).write_text(text)
    return directory


class TrialExit(unittest.TestCase):
    def test_pipeline_without_pipefail(self):
        run = "set -euC\nffmpeg -progress pipe:1 | while read -r row; do :; done\n"
        with trial({"trial.done": "0\n", "run": run}) as root:
            with self.assertRaisesRegex(ValueError, "pipefail"):
                require_trial_exit(Path(root))

    def test_pipeline_with_pipefail(self):
        run = "set -euCo pipefail\nffmpeg -progress pipe:1 | while read -r row; do :; done\n"
        with trial({"trial.done": "0\n", "run": run}) as root:
            require_trial_exit(Path(root))

    def test_logical_or_is_not_a_pipeline(self):
        with trial({"trial.done": "0\n", "run": "set -euC\ntest -e x || true\n"}) as root:
            require_trial_exit(Path(root))

    def test_nonzero_marker(self):
        with trial({"trial.done": "1\n"}) as root:
            with self.assertRaisesRegex(ValueError, "exit 1"):
                require_trial_exit(Path(root))

    def test_failed_service(self):
        files = {"trial.done": "0\n", "service.log": "Result=timeout\nActiveState=failed\n"}
        with trial(files) as root:
            with self.assertRaisesRegex(ValueError, "Result=timeout"):
                require_trial_exit(Path(root))


if __name__ == "__main__":
    unittest.main()
