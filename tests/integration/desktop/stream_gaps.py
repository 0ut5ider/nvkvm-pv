# ABOUTME: Check the live77 three-guest streaming evidence against each Mutter build.
# ABOUTME: Measure decoder output spacing independently from nominal video timestamps.
import json
from pathlib import Path
import re
import sys

BUILDS = {
    "base": "4323c60b20033652fe03b4e61b4f7a198a86a173a842363450e883be3b8b8227",
    "patched": "0597e15da2662c682d20a12702d4d761725f3a13b6050ec0fe8c2271da9d6cd6",
}


def gaps(samples):
    intervals = [b - a for a, b in zip(samples, samples[1:])]
    if not intervals or min(intervals) < 0:
        raise ValueError("missing or unordered samples")
    return max(intervals), sum(delta >= 1000 for delta in intervals)


def check(directory):
    def read(name):
        return (directory / name).read_text()

    if any(read(name).strip() != "0" for name in ("trial.done", "receiver.done")):
        raise ValueError("incomplete transfer")
    sender = read("desktop.log")
    timing = re.search(r"^(\d+\.\d+)\ncodes 0 0\n(\d+\.\d+)$", sender, re.M)
    digest = re.search(r"^([0-9a-f]{64})  local.ts$", sender, re.M)
    build = re.search(r"^([0-9a-f]{64})  (.*mutter76-(base|patched)/libmutter-16.so.0)$", sender, re.M)
    if (not build or build[1] != BUILDS[build[3]]
            or not any(line.endswith(" " + build[2]) for line in sender[:build.start()].splitlines())):
        raise ValueError("unexpected Mutter build or missing mapping")
    if not timing or not digest or "sample complete" not in sender:
        raise ValueError("missing capture evidence")
    start, end = map(float, timing.groups())
    receiver = read("receiver.log").splitlines()
    if receiver[2] != digest[1] + "  received.ts":
        raise ValueError("transport digest mismatch")
    peer = json.loads(read("peer.log").splitlines()[1])
    if not (peer["status"] == "ok" and peer["extra"]["verified"] is True and peer["unit"] == "TFLOP/s"
            and end - start >= 20
            and peer["window_start_unix"] <= start < end <= peer["window_end_unix"]):
        raise ValueError("unverified or incomplete CUDA overlap")
    events = read("events")
    if ".set_barrier(" not in events or ".set_timestamp(" not in events:
        raise ValueError("missing native timing requests")
    submitted = [float(line[1:line.index("]")]) for line in events.splitlines()
                 if ".attach(wl_buffer" in line]
    frames = read("decoded.md5").splitlines()
    hashes = []
    for row in frames:
        if row.startswith("0,"):
            fields = row.split(",")
            if int(fields[2]) != len(hashes) or int(fields[4]) != 1382400:
                raise ValueError("unexpected decoded frame sequence")
            hashes.append(fields[5].strip())
    times = [tuple(map(int, line.split())) for line in read("times").splitlines()]
    if not (len(times) == len(hashes) == int(receiver[3]) and len(set(hashes)) == int(receiver[4])):
        raise ValueError("inconsistent frame counts")
    rx, pauses = gaps([mono / 1e6 for mono, wall in times])
    if not (peer["window_start_unix"] <= times[0][1] / 1e9 <= times[-1][1] / 1e9 <= peer["window_end_unix"]):
        raise ValueError("decoder reports outside CUDA window")
    tx, stalls = gaps(submitted)
    print(f"{directory.name} {build[3]} {len(hashes)} frames {len(set(hashes))} distinct "
          f"{len(hashes)/(end-start):.2f} fps {peer['value']:.2f} TFLOP/s "
          f"max gaps in ms (count >=1s) sender {tx:.1f} ({stalls}) receiver {rx:.1f} ({pauses})")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: stream_gaps.py TRIAL [TRIAL ...]")
    for arg in sys.argv[1:]:
        check(Path(arg))
