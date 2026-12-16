# ABOUTME: Verify a complete live Warzone NVENC stream against its local recording.
# ABOUTME: Measure decoded menu responses and raw capture changes during play.
import argparse
from pathlib import Path
import re

from comfy_mixed import require
from generation_stream import LIBRARY
from rdp_game_rejoin import classify, responses
from warzone_comfy import BEGIN, END, intervals, stats, submissions


def sequence(pan):
    events = []
    for i in range(6):
        t = 1 + 6*i
        events.extend([(t, 65307, 1), (t+.04, 65307, 0)])
        if pan:
            for j, key in enumerate([65363, 65361]*3):
                events.extend([(t+.8+j*.5, key, 1), (t+1.08+j*.5, key, 0)])
        events.extend([(t+4, 65307, 1), (t+4.04, 65307, 0)])
    return events


def verify_frames(raw, recorded, rows, total):
    require(total > 0 and total == len(raw) == len(recorded), "missing sender data")
    require(len(rows) == total, "incomplete live stream")
    require(all(re.fullmatch(r"[a-f0-9]{32}", digest) for digest in recorded),
            "invalid reference hash")
    require([r[4] for r in rows] == recorded, "live frames differ from recording")
    require(all(re.fullmatch(r"0x[a-f0-9]{8}", digest) for digest in raw), "invalid raw checksum")


def report(root):
    def read(name):
        return (root / name).read_text()

    require(read("trial.done").strip() == "0", "trial failed")
    log = read("desktop.log")
    game = read("cube.log")
    require(LIBRARY in log and "width=(int)1920, height=(int)1080" in log
            and "h264_nvenc" in read("desktop") and "h264_cuvid" in read("receiver"),
            "unexpected stream configuration")
    require(all(x in game for x in ("Picking device: NVIDIA GeForce RTX 3080",
            "Using VMA allocator vulkanApiVersion", "Drawable Size in Pixels (1920, 1080)",
            "Loading scenario file wrf/cam1/cam1a.gam", "shutting down graphics subsystem")),
            "unexpected game")
    commits, keys = submissions(game)
    pan = "schedule(True)" in read("receiver")
    expected = sequence(pan)
    forwarded = re.findall(r"^sent (\d+) (\d+) ([01]) ", read("input.log"), re.M)
    require(forwarded == [(str(i), str(k), str(s)) for i, (_, k, s) in enumerate(expected)],
            "missing forwarded input")
    codes = {65307: 1, 65363: 106, 65361: 105}
    delivered = re.findall(r"wl_keyboard#\d+\.key\(\d+, \d+, (\d+), ([01])\)", game)
    require(delivered == [(str(codes[k]), str(s)) for _, k, s in expected], "lost game input")
    sent = [l.split() for l in read("receiver.log").splitlines() if l.startswith("key ")]
    require(len(sent) == len(expected), "incomplete receiver commands")
    samples, starts = [], []
    for i, ((due, key, state), (_, index, stamp, k, s)) in enumerate(zip(expected, sent)):
        t = float(stamp)
        require((int(index), int(k), int(s)) == (i, key, state) and due <= t < due+.25,
                "unexpected key schedule")
        if key == 65307 and state:
            starts.append(t)
            samples.append((t, f"key {stamp} {stamp} {due}"))

    def hashes(name):
        return [row.split(",")[-1].strip() for row in read(name).splitlines() if row.startswith("0,")]

    raw, recorded = hashes("raw.crc"), hashes("reference")
    rows = [line.split() for line in read("frames").splitlines()]
    total = int(re.search(r"^total live (\d+)$", log, re.M)[1])
    verify_frames(raw, recorded, rows, total)
    ticks = []
    for i, (n, stamp, a, b, _) in enumerate(rows):
        t = float(stamp)
        require(int(n) == i and (not ticks or t > ticks[-1]), "invalid decoder timing")
        ticks.append(t)
        samples.append((t, f"frame {stamp} {stamp} {a} {b} {classify(float(a),float(b))}"))
    events = "\n".join(row for _, row in sorted(samples))
    delays, _, _ = responses(events, [k for k, code, state in expected if code == 65307 and state])
    game_count, decoded, changed = 0, 0, 0
    gaps = []
    for key, start in zip(keys[::2], starts[::2]):
        game_count += len(intervals(commits, key)) + 1
        gaps.extend(intervals(ticks, start))
        for i, t in enumerate(ticks):
            if start+BEGIN <= t < start+END:
                decoded += 1
                changed += raw[i] != raw[i-1]
    duration = 6*(END-BEGIN)
    print(root.name, "frames", total, "keys", len(delivered))
    print("game / decoded / changed raw per second",
          *(round(n/duration, 2) for n in (game_count, decoded, changed)))
    print("decode gap median/p95/max ms", stats(gaps))
    print("menu median/p95/max ms", stats(delays), delays)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("trials", type=Path, nargs="+")
    for path in parser.parse_args().trials:
        report(path)
