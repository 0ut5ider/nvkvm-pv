# ABOUTME: Compare NVENC driver waits across two FFmpeg input configurations.
# ABOUTME: Match the DMA mapping by command sequence and follow the issuing thread.
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import sys
import tarfile


PREFIX = "c038464e c028465e c020462a c020462a c0384627 c0404657".split()
EVENT = re.compile(r"\s*(\S+-\d+)\s+\[\d+\]\s+\S+\s+(\d+\.\d+): (.*)")


def driver_calls(trace):
    count = re.search(r"entries-in-buffer/entries-written:\s*(\d+)/(\d+)", trace)
    if not count or count[1] != count[2]:
        raise ValueError("lost trace records")
    active = {}
    calls = []
    for line in trace.splitlines():
        match = EVENT.match(line)
        if not match:
            continue
        tid, timestamp, event = match.groups()
        if event.startswith("sys_ioctl("):
            active[tid] = [tid, float(timestamp), re.search(r"cmd: (\w+)", event)[1]]
        elif event.startswith("nvkvm_ioctl "):
            calls.append(active[tid])
        elif event.startswith("sys_ioctl ->") and tid in active:
            active.pop(tid).extend([float(timestamp), int(event.split()[-1], 16)])
    return calls


def measure(trace):
    calls = driver_calls(trace)
    commands = [c[2] for c in calls]
    hits = [i for i in range(len(PREFIX), len(calls))
            if commands[i-len(PREFIX):i] == PREFIX]
    if not hits:
        raise ValueError("no matching DMA mapping")
    return [(i, *follow(calls, commands, i)) for i in hits]


def follow(calls, commands, i):
    mapping = calls[i-1]
    j = next(j for j in range(i, len(calls)) if calls[j][0] == mapping[0])
    if any(len(c) != 5 or c[4] for c in calls[i-1:j+1]):
        raise ValueError("incomplete or failed syscall")
    return commands[j], tuple(commands[i:j]), calls[j][1] - mapping[3]


def replay(path):
    groups = defaultdict(list)
    with tarfile.open(path / "raw.tgz") as archive:
        def read(name):
            return archive.extractfile(name).read()

        results = read("results.jsonl").splitlines()
        expected = {"events54": 167, "enc87d": 96, "enc87m": 96}
        if len(results) != expected[path.name]:
            raise ValueError("incomplete attempt series")
        failures = 0
        for i, line in enumerate(results, 1):
            row = json.loads(line)
            log = read(f"{i}.log")
            outcomes = {"pass": b"1 frames encoded; 1 packets muxed",
                        "error10": b"InitializeEncoder failed: out of memory (10)",
                        "error20": b"InitializeEncoder failed: generic error (20)"}
            if row["i"] != i or [k for k, v in outcomes.items() if v in log] != [row["result"]]:
                raise ValueError(f"inconsistent output at {i}")
            matches = measure(gzip.decompress(read(f"{i}.trace.gz")).decode())
            failures += row["result"] != "pass"
            for position, command, other, gap in matches:
                groups[row["result"], position, command, other].append(gap)
        if path.name != "events54" and int(read("trial.done")) != int(bool(failures)):
            raise ValueError("exit status mismatch")
    for key, gaps in groups.items():
        print(path.name, key, len(gaps), f"{min(gaps):.6f} to {max(gaps):.6f} s")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        replay(Path(arg))
