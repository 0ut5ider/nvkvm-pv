# ABOUTME: Check the two completed stream72 desktop transfers and their timing.
# ABOUTME: Compare MPEG-TS digests, decoded motion and the concurrent CUDA window.
import json
import re
import sys
from pathlib import Path


def check_trial(directory, receiver):
    if (directory / "trial.done").read_text().strip() != "0":
        raise ValueError("sender failed")
    log = (directory / "desktop.log").read_text()
    timing = re.search(r"^(\d+\.\d+)\ncodes 0 0\n(\d+\.\d+)$", log, re.M)
    digest = re.search(r"^([a-f0-9]{64})  local.ts$", log, re.M)
    if not timing or not digest:
        raise ValueError("missing capture times or local digest")
    start, end = map(float, timing.groups())
    lines = (directory / receiver).read_text().splitlines()
    if lines[0] != "0" or lines[3] != digest[1] + "  received.ts":
        raise ValueError("receiver failed or stream changed")
    if lines[4:6] != ["360", "360"] or lines[-1].split()[:2] != ["359", "359"]:
        raise ValueError("missing, repeated or stationary frames")
    if end <= start:
        raise ValueError("invalid time interval")
    if directory.name == "e3":
        peer = json.loads((directory / "peer.log").read_text().splitlines()[1])
        if peer["status"] != "ok" or peer["extra"]["verified"] is not True:
            raise ValueError("CUDA verification failed")
        if not peer["window_start_unix"] <= start < end <= peer["window_end_unix"]:
            raise ValueError("CUDA window does not cover capture")
        print(f'Concurrent CUDA {peer["value"]:.2f} {peer["unit"]}')
    print(f"{directory.name} 360 distinct frames in {end-start:.3f}s ({360/(end-start):.2f} fps)")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    check_trial(root / "e2", "receiver.txt")
    check_trial(root / "e3", "receiver.stats")
