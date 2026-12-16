# ABOUTME: Check synchronized CUDA and desktop capture and encoder evidence.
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
    order = config[2].split()
    if sorted(order) == ["nv12", "nv12", "raw", "raw"]:
        expected = ["idle", *order]
        window = 6
    elif sorted(order) in (["encode", "large", "pipe", "sink"],
                           ["p1d0", "p1d2", "p4d0", "p4d2"]):
        expected = order
        window = 7
    else:
        raise ValueError("unknown capture series")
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
        if not (window <= seconds < window + 1
                and peer["window_start_unix"] <= end-seconds < end <= peer["window_end_unix"]):
            raise ValueError("measurement outside CUDA window")
        if min(int(presented), int(attached)) <= 0:
            raise ValueError("no Wayland activity")
        if mode == "idle":
            if int(captured):
                raise ValueError("unexpected capture")
        else:
            fmt = "BGRx" if mode == "raw" else "NV12"
            caps = [f"format=(string){fmt}", f"max-framerate=(fraction){hz}/1",
                    "width=(int)1280", "height=(int)720"]
            if int(captured) <= 0 or not all(item in lines[i+1] for item in caps):
                raise ValueError("unexpected GStreamer output")
        samples.append((mode, seconds, int(presented), int(captured)))
    modes = [row[0] for row in samples]
    if modes != expected:
        raise ValueError("missing or reordered samples")
    if window == 7:
        verify_outputs(samples, log, read("decoded"))
    for mode in dict.fromkeys(expected):
        rows = [row for row in samples if row[0] == mode]
        seconds, presented, captured = (sum(row[i] for row in rows) for i in (1, 2, 3))
        print(f"{trial.name} {hz} Hz {mode} presented/s {presented/seconds:.2f} buffers/s {captured/seconds:.2f}")


def verify_outputs(samples, log, verified):
    for mode, _, _, measured in samples:
        total = re.search(rf"^total {mode} (\d+)$", log, re.M)
        if not total or int(total[1]) < measured:
            raise ValueError("incomplete sink count")
        if mode == "sink":
            continue
        size = 1048576 if mode == "large" else 65536
        if f"pipe {mode} {size}" not in log.splitlines():
            raise ValueError("unexpected pipe capacity")
        if mode == "pipe":
            continue
        frames = re.search(rf"^{mode}\n[0-9a-f]{{64}}  {mode}\.ts\n(\d+) (\d+)$", verified, re.M)
        if not frames or frames[1] != total[1] or frames[2] != frames[1]:
            raise ValueError("missing or inconsistent decoded frames")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: capture_rates.py TRIAL [TRIAL ...]")
    for path in sys.argv[1:]:
        check(Path(path))
