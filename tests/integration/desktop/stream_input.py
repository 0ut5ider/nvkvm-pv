# ABOUTME: Verify remote space presses through Wayland, GTK and six CUVID sessions.
# ABOUTME: Measure from send to the first changed crop on the receiver clock.
from pathlib import Path
import re
from statistics import median
import sys

from generation_stream import LIBRARY, check_answers


def check(root):
    def read(name):
        return (root / name).read_text()

    if any(read(f"{name}.done").strip() != "0" for name in ("trial", "receiver")):
        raise ValueError("incomplete trial")
    log = read("desktop.log")
    pid, = re.findall(r"^encoder (\d+) ", log, re.M)
    if re.findall(r"^closed (\d+) ", log, re.M) != [pid] or LIBRARY not in log:
        raise ValueError("unexpected desktop or encoder")
    if "h264_nvenc" not in read("desktop") or "h264_cuvid" not in read("receive.sh"):
        raise ValueError("unexpected codecs")
    inputs = read("input.log").splitlines()
    if not inputs[0].startswith("focused ") or [
        line.split()[:2] for line in inputs[1:]
    ] != [["sent", str(i)] for i in range(24)]:
        raise ValueError("missing focus or input")
    keys = re.findall(r"\.key\(\d+, \d+, 57, ([01])\)", read("keyboard.log"))
    expected = ["0 #2060e0"]
    for n in range(1, 25):
        expected.extend(["key 32", f"{n} " + ("#f06020" if n % 2 else "#2060e0")])
    if keys != ["1", "0"] * 24 or read("colors.log").splitlines() != expected:
        raise ValueError("unexpected Wayland or GTK events")

    rows = [line.split() for line in read("receiver.log").splitlines()]
    if len(rows) != 60:
        raise ValueError("incomplete receiver log")
    delays = []
    steady_frames = []
    joins = []
    last_close = 0
    for i in range(6):
        session = rows[10*i:10*i+10]
        opened, closed = session[0], session[-1]
        if (opened[:2] != ["open", str(i)] or closed[:2] != ["close", str(i)]
                or closed[4:] != ["4", "0"]):
            raise ValueError("receiver failed")
        frames = [list(map(int, line.split())) for line in read(f"{i}.frames").splitlines()]
        if [f[0] for f in frames] != list(range(120)):
            raise ValueError("missing frames")
        ticks = [f[1] for f in frames]
        begin, end = int(opened[2]), int(closed[2])
        if not last_close < begin <= ticks[0] < ticks[-1] <= end or ticks != sorted(set(ticks)):
            raise ValueError("invalid receiver timing")
        last_close = end
        if i:
            joins.append((ticks[0]-begin)/1e6)
        else:
            first = frames[0][2]/1e9
        changes = []
        orange = False
        for n, _, _, r, g, b in frames:
            if not (r > 180 and b < 100 or b > 150 and r < 100):
                raise ValueError("unknown color")
            if orange != (r > 180):
                changes.append(n)
                orange = not orange
        if len(changes) != 4:
            raise ValueError("unexpected color transitions")
        due = 6
        for j, frame in enumerate(changes):
            send, reply = session[1+2*j:3+2*j]
            if (send[:4] != ["send", str(i), str(j), str(due)]
                    or reply != ["response", str(i), str(j), str(frame), str(ticks[frame])]
                    or not due < frame or not ticks[due] <= int(send[4]) < ticks[due+1]):
                raise ValueError("input does not match first changed frame")
            delays.append((ticks[frame]-int(send[4]))/1e6)
            # The first send can occur while FFmpeg drains its probe buffer.
            if j:
                steady_frames.append(frame - due)
            due = frame + 12
    jobs = check_answers(read("peer.log"), 9, first+1, frames[-1][2]/1e9-1)
    print("Qwen jobs inside receiver span", jobs)
    print("frame offsets after first input, min/median/max",
          min(steady_frames), median(steady_frames), max(steady_frames))
    for name, values in (("input", delays), ("rejoin", joins)):
        print(name, len(values), "ms min/median/max", min(values), median(values), max(values))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
