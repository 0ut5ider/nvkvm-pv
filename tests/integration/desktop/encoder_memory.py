# ABOUTME: Compare guest memory samples during successful and failed NVENC starts.
# ABOUTME: Check the process status and actual packet output before grouping jobs.
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys


def check(root):
    runs, limit, mib = {
        "enc84": (96, 3, 4096),
        "enc85": (96, 2, 4096),
        "enc86d": (48, 2, 4096),
        "enc86m": (48, 2, 2048),
    }[root.name]
    lines = (root / "trial.log").read_text().splitlines()
    if not lines[0].startswith("baseline ") or not lines[-1].startswith("failures "):
        raise ValueError("missing baseline or final result")
    groups = defaultdict(list)
    failures = 0
    for i, row in enumerate(lines[1:-1], 1):
        job, status, elapsed, cpu = row.split()
        if int(job) != i:
            raise ValueError("missing attempt")
        text = (root / f"{job}.log").read_text()
        size = (root / f"{job}.ts").stat().st_size
        error = re.search(r"InitializeEncoder failed: ([^\n]+)", text)
        if error and int(status) and not size:
            key = error[1]
            failures += 1
        elif not error and status == "0" and size and "1 frames encoded; 1 packets muxed" in text:
            frames = subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
                "-f", "mpegts", "-i", str(root / f"{job}.ts"), "-threads", "1",
                "-f", "framemd5", "-"
            ], text=True)
            if sum(line.startswith("0,") for line in frames.splitlines()) != 1:
                raise ValueError(f"expected one decoded frame in {job}")
            key = "packet"
        else:
            raise ValueError(f"unexpected outcome in {job}")
        samples = [list(map(float, line.split())) for line in
                   (root / f"{job}.samples").read_text().splitlines()]
        if len(samples) < 2 or any(len(s) != 10 or s[6] != mib * 2**20 or
                                   s[7] + s[8] != s[6] or min(s[7:9]) < 0 for s in samples):
            raise ValueError(f"invalid guest VRAM samples in {job}")
        gaps = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
        if min(gaps) <= 0 or samples[-1][-1] - samples[0][0] < float(elapsed) - .1:
            raise ValueError(f"incomplete timing in {job}")
        free = min(s[7] for s in samples) / 2**20
        sessions = max(s[1] for s in samples)
        groups[key].append((float(elapsed), float(cpu), free, max(gaps), sessions))
        if error:
            print(job, key, elapsed, cpu, free)
    if (failures != int(lines[-1].split()[1]) or
            int((root / "trial.done").read_text()) != int(bool(failures)) or
            len(lines) > runs + 2 or failures > limit or
            not (len(lines) == runs + 2 or failures == limit)):
        raise ValueError("incomplete series")
    for key, rows in groups.items():
        print(key, len(rows))
        for label, values in zip(("elapsed", "user", "min free MiB", "max gap", "sessions"), zip(*rows)):
            print(f"  {label} {min(values):.4f} to {max(values):.4f}")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
