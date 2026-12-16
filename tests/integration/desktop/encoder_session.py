# ABOUTME: Compare host NVML session activity with isolated guest FFmpeg jobs.
# ABOUTME: Use host sampling brackets and same-thread guest queue observations.
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import sys
import tarfile

from encoder_status import inspect


def session(rows):
    """Return a lower bound on observed duration and the largest sampling gap."""
    if len(rows) < 3 or any(len(row) != 11 or row[0] > row[1] for row in rows):
        raise ValueError("malformed session series")
    gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
    if any(a[1] > b[0] for a, b in zip(rows, rows[1:])):
        raise ValueError("unordered host samples")
    active = [r for r in rows if r[2]]
    if not active or rows[0][2] or rows[-1][2]:
        raise ValueError("missing idle brackets or no encoder observed")
    if any(r[2] != 1 or r[3] <= 0 or r[4] <= 0 for r in active):
        raise ValueError("expected one host encoder")
    if len({tuple(r[3:7]) for r in active}) != 1:
        raise ValueError("encoder identity changed")
    if any(r[2] == 0 and active[0][0] < r[0] < active[-1][0] for r in rows):
        raise ValueError("discontinuous session")
    sizes = sorted({tuple(map(int, r[7:9])) for r in active})
    duration = max(0, active[-1][0] - active[0][1])
    return tuple(active[0][3:5]), tuple(sizes), any(r[9] > 0 for r in active), duration, max(gaps)


def replay(root):
    def host(index):
        rows = (root / f"{index}.samples").read_text().splitlines()
        return session([list(map(float, line.split())) for line in rows])

    pilot, size, fps, _, _ = host(0)
    if not fps or (1280, 720) not in size or "180 frames encoded; 180 packets muxed" not in (root / "0.log").read_text():
        raise ValueError("calibration failed")
    identities = {pilot}
    jobs = (root / "series.log").read_text().splitlines()
    groups = defaultdict(list)
    failures = 0
    with tarfile.open(root / "guest.tgz") as archive:
        for i, line in enumerate(jobs, 1):
            number, rc = map(int, line.split())
            report = (root / f"{i}.log").read_text()
            summary, = [json.loads(s[7:]) for s in report.splitlines() if s.startswith("RESULT ")]
            result = summary["result"]
            log = archive.extractfile(f"{i}/1.log").read().decode()
            trace = gzip.decompress(archive.extractfile(f"{i}/1.trace.gz").read()).decode()
            passed = "90 frames encoded; 90 packets muxed" in log
            error = re.search(r"InitializeEncoder failed: .*?\((10|20)\)", log)
            if passed == bool(error) or number != i or rc != int(bool(error)):
                raise ValueError(f"unexpected guest outcome {i}")
            if result != ("pass" if passed else "error" + error[1]):
                raise ValueError(f"summary mismatch {i}")
            failures += rc
            identity, sizes, active, duration, gap = host(i)
            if identity in identities:
                raise ValueError("repeated host session")
            identities.add(identity)
            sites = list(inspect(trace, log, True, queue=True, page=True))
            for site, cmd, counters, changes, wait in sites:
                groups[result, sizes, active, site, cmd, counters, changes].append((duration, gap, wait))
            if error:
                print("failed job", i, result)
    if not (len(jobs) == 96 or failures == 2) or len(jobs) > 96:
        raise ValueError("incomplete run")
    if int((root / "series.done").read_text()) != int(bool(failures)):
        raise ValueError("series status mismatch")
    for key, matches in groups.items():
        durations, gaps, waits = zip(*matches)
        print(key, len(matches), f"host span {min(durations):.4f}..{max(durations):.4f}s",
              f"largest gap {max(gaps):.4f}s guest wait {min(waits):.6f}..{max(waits):.6f}s")


if __name__ == "__main__":
    replay(Path(sys.argv[1]))
