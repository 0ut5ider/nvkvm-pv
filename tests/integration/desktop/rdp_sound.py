# ABOUTME: Verify 440 Hz left and 880 Hz right at both ends of an RDP trial.
# ABOUTME: Check signed PCM level, frequency content and gaps across reconnects.
from array import array
from math import cos, sin, tau
from pathlib import Path
import re
import sys

from rdp_rejoin import check

RATE = 48000
BLOCK = RATE // 10


def quality(samples, hz):
    phase = tau * hz / RATE
    c = [cos(i * phase) for i in range(BLOCK)]
    s = [sin(i * phase) for i in range(BLOCK)]
    good = 0
    for start in range(0, len(samples)-BLOCK+1, BLOCK):
        chunk = samples[start:start+BLOCK]
        power = sum(x*x for x in chunk)
        real = sum(x*y for x, y in zip(chunk, c))
        imag = sum(x*y for x, y in zip(chunk, s))
        if power and 2*(real*real+imag*imag) >= .95*power*BLOCK:
            good += 1
    return good


def analyze(path):
    data = path.read_bytes()
    if not data or len(data) % 4:
        raise ValueError("empty or partial stereo recording")
    silence = [(m.start(), m.end()) for m in re.finditer(b"\x00{1920,}", data)]
    gaps = [(a, b) for a, b in silence if a and b != len(data)]
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(map(abs, samples))
    counts = [quality(samples[ch::2], hz) for ch, hz in enumerate((440, 880))]
    print(path.name, "seconds", round(len(data)/(4*RATE), 3), "peak", peak,
          "clean 100 ms windows L/R", counts,
          "internal silence ms", [round((b-a)/192) for a, b in gaps])
    return peak, counts, gaps


def verify(root):
    check(root, 3)
    sent = re.findall(r"Trial sound frames (\d+)", (root/"weston.log").read_text())
    if len(sent) != 3 or min(map(int, sent)) < RATE*5:
        raise ValueError("missing server audio")
    sources = sorted(root.glob("source*.raw"))
    if len(sources) != 3:
        raise ValueError("expected three source recordings")
    for path in sources + [root/f"sound{i}.raw" for i in range(1, 4)]:
        peak, counts, gaps = analyze(path)
        if not 4800 <= peak <= 5050 or min(counts) < 50 or gaps:
            raise ValueError(f"check signal or gaps in {path.name}")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
