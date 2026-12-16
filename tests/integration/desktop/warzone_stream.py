# ABOUTME: Verify a complete live Warzone NVENC stream against its local recording.
# ABOUTME: Measure decoded menu responses and raw capture changes during play.
import argparse
from pathlib import Path
import re

from comfy_mixed import clock_bounds, prompts, prompt_windows, require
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


def screen_changes(rows, starts):
    ticks, changes, samples = [], [], []
    previous = None
    for stamp, a, b, crc in rows:
        t = float(stamp)
        require(0 <= t < 40 and (not ticks or ticks[-1] < t), "invalid screen timing")
        require(0 <= int(crc) < 2**32, "invalid screen checksum")
        if previous is not None and previous != crc:
            changes.append(t)
        previous = crc
        ticks.append(t)
        samples.append((t, f"frame {stamp} {stamp} {a} {b} {classify(float(a),float(b))}"))
    require(ticks and ticks[0] < .7 and ticks[-1] >= 36.8, "incomplete screen samples")
    for start in starts[::2]:
        intervals(changes, start)
    return samples, ticks, changes


def check_overlap(root, reference, log):
    _, ai, viewer = clock_bounds(root)
    _, jobs = prompt_windows(root / "ai", prompts(reference, 12), 38)
    first, = re.findall(r"^first ([\d.]+)$", log, re.M)
    last, = re.findall(r"^last ([\d.]+) ", log, re.M)
    left = float(first) + viewer[0]
    right = float(last) + viewer[1]
    require(jobs[0][0]+ai[1] < left < right < jobs[-1][1]+ai[0], "partial AI overlap")
    count = sum(left < a+ai[0] and b+ai[1] < right for a, b in jobs)
    require(count > 0, "no complete prompt during receiver session")
    print(root.name, "complete prompts during receiver session", count)


def report(root, reference=None):
    def read(name):
        return (root / name).read_text()

    require((root / "ai").is_dir() == (reference is not None), "check AI reference argument")
    if reference is not None:
        check_overlap(root, reference, read("receiver.log"))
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
    commands = samples.copy()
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
    if "-f sdl2" in read("receiver"):
        log = read("receiver.log")
        require("Geometry: 1920x1080" in log and "Traceback" not in log, "viewer failed")
        screen, times, changes = screen_changes(
            [line.split() for line in read("screen.log").splitlines()], starts)
        events = "\n".join(row for _, row in sorted(commands + screen))
        visible, _, _ = responses(events, [k for k, code, state in expected if code == 65307 and state])
        for name, values in (("samples", times), ("changes", changes)):
            gaps = [gap for start in starts[::2] for gap in intervals(values, start)]
            print("window", name, "per second", round((len(gaps)+6)/duration, 2),
                  "gap median/p95/max ms", stats(gaps))
        print("visible menu median/p95/max ms", stats(visible), visible)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ai-reference", type=Path)
    parser.add_argument("trials", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.trials:
        report(path, args.ai_reference)
