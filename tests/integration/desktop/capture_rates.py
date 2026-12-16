# ABOUTME: Check synchronized CUDA and desktop evidence from stage80.
# ABOUTME: Report Wayland presentations and GStreamer buffers per measured second.
import json
from pathlib import Path
import re
import sys

LIBRARY = "983dd55c85690c08fe5316a51cec1bc45750078c256587b76e62e84d44bdadd9"


def check(trial):
    def read(name):
        return (trial / name).read_text()

    if read("trial.done").strip() != "0":
        raise ValueError("incomplete trial")
    peer = json.loads(read("peer.log").splitlines()[1])
    if peer["status"] != "ok" or peer["extra"]["verified"] is not True:
        raise ValueError("unverified CUDA workload")
    log = read("desktop.log")
    config = re.search(r"^hz=(60|120); modes='([^']+)'$", read("desktop"), re.M)
    if not config or LIBRARY not in log or "NVIDIA GeForce RTX 3080" not in log:
        raise ValueError("unexpected desktop")
    hz = int(config[1])
    feedback = re.search(r"\.presented\(\d+, \d+, \d+, (\d+),", log)
    if not feedback or abs(int(feedback[1]) - 1e9 / hz) > 1:
        raise ValueError("unexpected Wayland refresh interval")
    samples = []
    lines = log.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("stage "):
            continue
        _, mode, timestamp, duration, presented, attached, captured = line.split()
        end, seconds = float(timestamp), float(duration)
        if not (6 <= seconds < 7 and peer["window_start_unix"] <= end-seconds < end <= peer["window_end_unix"]):
            raise ValueError("measurement outside CUDA window")
        if min(int(presented), int(attached)) <= 0:
            raise ValueError("no Wayland activity")
        if mode == "idle":
            if int(captured):
                raise ValueError("unexpected capture")
        else:
            fmt = {"raw": "BGRx", "nv12": "NV12"}[mode]
            caps = [f"format=(string){fmt}", f"max-framerate=(fraction){hz}/1",
                    "width=(int)1280", "height=(int)720"]
            if int(captured) <= 0 or not all(item in lines[i+1] for item in caps):
                raise ValueError("unexpected GStreamer output")
        samples.append((mode, seconds, int(presented), int(captured)))
    modes = [row[0] for row in samples]
    if modes != ["idle", *config[2].split()] or modes.count("raw") != 2 or modes.count("nv12") != 2:
        raise ValueError("missing or reordered samples")
    for mode in ("idle", "raw", "nv12"):
        rows = [row for row in samples if row[0] == mode]
        seconds, presented, captured = (sum(row[i] for row in rows) for i in (1, 2, 3))
        print(f"{trial.name} {hz} Hz {mode} presented/s {presented/seconds:.2f} buffers/s {captured/seconds:.2f}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: capture_rates.py TRIAL [TRIAL ...]")
    for path in sys.argv[1:]:
        check(Path(path))
