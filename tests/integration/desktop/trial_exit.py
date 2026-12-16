# ABOUTME: Accept a guest trial only when its exit marker can report every failure.
# ABOUTME: Rejects nonzero markers, failed services and pipelines run without pipefail.
from pathlib import Path
import re


PIPE = re.compile(r"(?<![|>])\|(?![|&])")


def require_trial_exit(root: Path, marker="trial.done"):
    status = (root / marker).read_text().strip()
    if status != "0":
        raise ValueError(f"{root.name}: exit {status}")
    service = root / "service.log"
    if service.exists():
        result = re.search(r"^Result=(\S+)$", service.read_text(), re.M)
        if result and result[1] != "success":
            raise ValueError(f"{root.name}: Result={result[1]}")
    # In mix116 `ffmpeg ... | while read` wrote 0 to trial.done while
    # systemd recorded Result=timeout: without pipefail the shell reports the
    # status of the reading loop, never the status of FFmpeg.
    run = root / "run"
    if run.exists():
        script = run.read_text()
        if PIPE.search(script) and "pipefail" not in script:
            raise ValueError(f"{root.name}: pipeline without pipefail")
