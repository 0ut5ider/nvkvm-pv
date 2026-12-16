# ABOUTME: Measure audio arrival relative to visual responses in three FreeRDP viewers.
# ABOUTME: Use dominant channel swaps and receiver monotonic time for each input.
from array import array
from pathlib import Path
import re
import statistics
import sys

from rdp_rejoin import check


def changes(data, log):
    stamps = []
    for i, line in enumerate(log.splitlines()):
        index, stamp, *rest = map(int, line.split())
        if index != i or (stamps and stamp <= stamps[-1]):
            raise ValueError("invalid audio timestamps")
        stamps.append(stamp)
    if not stamps or len(data) != len(stamps)*960:
        raise ValueError("incomplete audio capture")
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    state = None
    edges = []
    for i, stamp in enumerate(stamps):
        start = i*480
        left, right = [max(samples[start+k:start+480:2]) for k in (0, 1)]
        if left > 4000 and right < 1500:
            current = 0
        elif right > 4000 and left < 1500:
            current = 1
        else:
            continue
        if state is None and current:
            raise ValueError("missing initial left tone")
        if state is not None and state != current:
            edges.append(stamp)
        state = current
    return edges


def report(root):
    check(root, 3, jobs=8)
    if (root/"monitor.raw").exists():
        sent = changes((root/"monitor.raw").read_bytes(), (root/"monitor.log").read_text())
        actions = [tuple(map(int, line.split())) for line in (root/"actions.log").read_text().splitlines()]
        if len(sent) != 90 or [i for i, _ in actions] != list(range(91)):
            raise ValueError("missing desktop changes")
        local = [(t - start)/1e6 for t, (_, start) in zip(sent, actions[1:])]
        if min(local) < 0:
            raise ValueError("desktop sound before application change")
        print("desktop action to sink monitor median ms", round(statistics.median(local), 1))
    visual = re.findall(r"^visual (\d+) (\d+) (\d+)$", (root/"result.log").read_text(), re.M)
    if [int(v[0]) for v in visual] != list(range(1, 31))*3:
        raise ValueError("missing visual responses")
    for i in range(1, 4):
        data = (root/f"sound{i}.raw").read_bytes()
        edges = changes(data, (root/f"capture{i}.log").read_text())
        gaps = [round(len(m[0])/192, 1) for m in re.finditer(b"\x00{1920,}", data)
                if m.start() and m.end() != len(data)]
        print(i, "internal digital silence >=10 ms", gaps)
        if len(edges) != 30:
            raise ValueError(f"connection {i} has {len(edges)} audio changes")
        delays = []
        for (_, start, seen), stamp in zip(visual[(i-1)*30:i*30], edges):
            if int(start) >= min(int(seen), stamp):
                raise ValueError("response before request")
            delays.append((stamp-int(seen))/1e6)
        print(i, "sound minus picture ms min/median/max",
              *(round(f(delays), 1) for f in (min, statistics.median, max)))


if __name__ == "__main__":
    report(Path(sys.argv[1]))
