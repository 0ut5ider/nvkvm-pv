# ABOUTME: Verify a complete live Warzone NVENC stream against its local recording.
# ABOUTME: Measure decoded menu responses and raw capture changes during play.
import argparse
from pathlib import Path
import re

from comfy_mixed import clock_bounds, prompts, prompt_windows, require
from generation_stream import LIBRARY
from rdp_game_rejoin import classify, responses
from warzone_comfy import BEGIN, END, intervals, stats, submissions
from trial_exit import require_trial_exit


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
    require(total > 0 and total == len(recorded), "missing sender data")
    if raw is not None:
        require(len(raw) == total, "missing sender checksums")
        require(all(re.fullmatch(r"0x[a-f0-9]{8}", digest) for digest in raw),
                "invalid raw checksum")
    require(len(rows) == total, "incomplete live stream")
    require(all(re.fullmatch(r"[a-f0-9]{32}", digest) for digest in recorded),
            "invalid reference hash")
    require([r[4] for r in rows] == recorded, "live frames differ from recording")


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


def pauses(lines):
    previous = None
    result = []
    for line in lines:
        stamp, frames, read, written, size = line.split()
        t, counts = float(stamp), (int(read), int(written))
        if previous is not None:
            require(0 < t-last <= 1, "missing trace sample")
            require(all(a <= b for a, b in zip(previous, counts)), "byte counter reset")
        if counts != previous:
            if previous is not None and last-start >= 1:
                result.append((start, last))
            start = t
        last, previous = t, counts
    require(previous is not None, "empty trace")
    if last-start >= 1:
        result.append((start, last))
    return result


def check_overlap(root, reference, log):
    desktop, ai, viewer = clock_bounds(root)
    _, jobs = prompt_windows(root / "ai", prompts(reference, 12), 38)
    first, = re.findall(r"^first ([\d.]+)$", log, re.M)
    ends = re.findall(r"^last ([\d.]+) ", log, re.M)
    if not ends:
        require((root / "trial.done").read_text().strip() != "0", "missing receiver end")
        print("failed receiver, using final trace sample for diagnostics")
        ends = [(root / "receiver.trace").read_text().splitlines()[-1].split()[0]]
    last, = ends
    first, last = float(first), float(last)
    count = sum(first+viewer[1] < a+ai[0] and b+ai[1] < last+viewer[0] for a, b in jobs)
    require(count > 0, "no complete prompt during receiver session")
    print(root.name, "complete prompts during receiver session", count)
    if ((root / "sender.trace").exists() or
            ((root / "desktop").exists() and 'trace(pid,"sender"' in (root / "desktop").read_text())):
        for role, bounds in (("receiver", viewer), ("sender", desktop)):
            stops = pauses((root / (role + ".trace")).read_text().splitlines())
            print(role, "I/O pauses >=1s (duration, earliest and latest host start)",
                  [(round(b-a, 3), round(a+bounds[0], 3), round(a+bounds[1], 3))
                   for a, b in stops])
    require(jobs[0][0]+ai[1] < first+viewer[0] and last+viewer[1] < jobs[-1][1]+ai[0],
            "partial AI overlap")


def transport(lines, log, checksum):
    matches = re.findall(r"^transport (\d+) ([a-f0-9]{64})$", log, re.M)
    require(len(matches) == 1 and matches[0][1] == checksum, "transport digest mismatch")
    last, received, written, gap, backlog = 0, 0, 0, 0, 0
    for line in lines:
        stamp, size, sent = line.split()
        t, size, sent = float(stamp), int(size), int(sent)
        require(t >= last and received < size and written <= sent <= size, "invalid relay trace")
        if received:
            gap = max(gap, t-last)
        backlog = max(backlog, size-sent)
        last, received, written = t, size, sent
    require(received > 0 and received == int(matches[0][0]), "incomplete relay trace")
    return received, backlog, round(gap*1000, 2)


def verify_decoder(decoder, command, log):
    if decoder == "cuda":
        require("-hwaccel cuda -hwaccel_output_format nv12 -c:v h264 -i " in command,
                "missing native CUDA decoder options")
        # The MPEG-TS input probe can open a separate software context.
        _, _, playback = log.partition("Stream mapping:")
        formats = re.findall(r"\[h264 @ [^\]]+\] Reinit context to \d+x\d+, pix_fmt: (\w+)", playback)
        require(formats and set(formats) == {"cuda"}, "unverified CUDA decode")
        require("w:1920 h:1080 pixfmt:nv12" in playback, "missing NV12 transfer")
    else:
        require(f"-c:v {decoder} -i " in command and "-hwaccel " not in command,
                "unexpected decoder")


def compare_prefix(recorded, live, total):
    require(0 < len(live) <= len(recorded) == total, "incomplete offline decode")
    require(live == recorded[:len(live)], "different live prefix")
    return total-len(live)


def report(root, reference=None, single_output=False, decoder="h264_cuvid"):
    def read(name):
        return (root / name).read_text()

    def hashes(name):
        return [row.split(",")[-1].strip() for row in read(name).splitlines() if row.startswith("0,")]

    require((root / "ai").is_dir() == (reference is not None), "check AI reference argument")
    if (root / "software.md5").exists():
        total = int(re.search(r"^total live (\d+)$", read("desktop.log"), re.M)[1])
        live = [line.split()[-1] for line in read("frames").splitlines()]
        missing = compare_prefix(hashes("software.md5"), live, total)
        print("matched software prefix / missing live frames", len(live), missing)
    if reference is not None:
        check_overlap(root, reference, read("receiver.log"))
    if "socket.trace" in read("receiver"):
        lines = read("socket.trace").splitlines()
        result = transport(lines, read("receiver.log"), read("live.sha256").split()[0])
        print("transport bytes / peak pending bytes / max receive gap ms", result)
        require(f"Statistics: {result[0]} bytes read, 0 seeks" in read("decode.log"),
                "missing or incorrect decoder byte count")
    require_trial_exit(root)
    log = read("desktop.log")
    game = read("cube.log")
    verify_decoder(decoder, read("receiver"), read("decode.log"))
    require(LIBRARY in log and "width=(int)1920, height=(int)1080" in log
            and "h264_nvenc" in read("desktop"),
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

    require(("framecrc" in read("desktop")) != single_output, "unexpected checksum configuration")
    raw = None if single_output else hashes("raw.crc")
    recorded = hashes("reference")
    rows = [line.split() for line in read("frames").splitlines()]
    total = int(re.search(r"^total live (\d+)$", log, re.M)[1])
    if decoder == "cuda":
        require(re.findall(r"(\d+) frames decoded; 0 decode errors;", read("decode.log"))
                == [str(total)], "unexpected native CUDA decoder totals")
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
                if raw is not None:
                    changed += raw[i] != raw[i-1]
    duration = 6*(END-BEGIN)
    print(root.name, "frames", total, "keys", len(delivered))
    print("longest gap between decoded frames ms",
          round(1000*max(b-a for a, b in zip(ticks, ticks[1:])), 2))
    print("game / decoded per second", round(game_count/duration, 2), round(decoded/duration, 2))
    if raw is not None:
        print("changed raw per second", round(changed/duration, 2))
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
    parser.add_argument("--decoder", choices=("h264_cuvid", "h264", "cuda"), default="h264_cuvid")
    parser.add_argument("--single-output", action="store_true",
                        help="Expect the sender to omit its framecrc output")
    parser.add_argument("trials", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.trials:
        report(path, args.ai_reference, args.single_output, args.decoder)
