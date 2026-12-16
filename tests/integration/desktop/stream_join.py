# ABOUTME: Match separate live CUVID receiver sessions to one saved GNOME stream.
# ABOUTME: Measure process launch to first decoded hash and check Qwen overlap.
from pathlib import Path
import re
import sys

from generation_stream import LIBRARY, check_answers


def locate(source, frames):
    hits = [i for i, digest in enumerate(source)
            if digest == frames[0] and source[i:i+len(frames)] == frames]
    if len(hits) != 1:
        raise ValueError("decoded frames do not match one contiguous source interval")
    return hits[0]


def check(root):
    def read(name):
        return (root / name).read_text()

    if any(read(f"{name}.done").strip() != "0" for name in ("trial", "receiver")):
        raise ValueError("incomplete trial")
    log = read("desktop.log")
    started, = re.findall(r"^encoder (\d+) ", log, re.M)
    closed, = re.findall(r"^closed (\d+) ", log, re.M)
    if started != closed or LIBRARY not in log:
        raise ValueError("unexpected desktop or encoder")
    if "-c:v h264_nvenc" not in read("desktop") or "NVIDIA GeForce RTX 3080" not in log:
        raise ValueError("unexpected encoder or graphics device")
    source = [line.split(",")[-1].strip() for line in read("sender.md5").splitlines()
              if line.startswith("0,")]
    if len(source) != int(re.search(r"^total live (\d+)$", log, re.M)[1]):
        raise ValueError("incomplete sender recording")
    rows = read("receiver.log").splitlines()
    sessions = {"a95": 6, "b95": 10}[root.name]
    if len(rows) != 2*sessions or "h264_cuvid" not in read("receive.sh"):
        raise ValueError("missing receiver sessions")
    previous_end = previous_close = 0
    for i in range(sessions):
        opened = rows[2*i].split()
        closed = rows[2*i+1].split()
        if opened[:2] != ["open", str(i)] or closed[:2] != ["close", str(i)] or closed[4:] != ["90", "0"]:
            raise ValueError("receiver did not finish")
        begin, finish = int(opened[2]), int(closed[2])
        samples = [line.split() for line in read(f"{i}.frames").splitlines()]
        ticks = [int(row[0]) for row in samples]
        if (len(samples) != 90 or not previous_close < begin <= ticks[0] < ticks[-1] <= finish
                or any(a >= b for a, b in zip(ticks, ticks[1:]))):
            raise ValueError("invalid frame timing")
        start = locate(source, [row[2] for row in samples])
        if i and start <= previous_end:
            raise ValueError("expected a gap while disconnected")
        if not i:
            first = int(samples[0][1]) / 1e9
        previous_end, previous_close = start + len(samples), finish
        print(i, start, previous_end-1, "first hash ms", round((ticks[0]-begin)/1e6, 1))
    last = int(samples[-1][1]) / 1e9
    jobs = check_answers(read("peer.log"), 9, first+1, last-1)
    print(len(source), "source frames,", 90*sessions, "matched, Qwen jobs within receiver span", jobs)


if __name__ == "__main__":
    check(Path(sys.argv[1]))
