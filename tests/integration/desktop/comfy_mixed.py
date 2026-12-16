# ABOUTME: Check ComfyUI output against idle runs during GNOME and video work.
# ABOUTME: Count complete prompts inside both peer windows with clock uncertainty.
import argparse
import hashlib
from pathlib import Path
import re
import statistics


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def clock_bounds(host):
    samples = []
    for name in ("before", "after"):
        stamps = list(map(float, (host / name).read_text().splitlines()))
        require(len(stamps) == 9, "missing clock sample")
        bounds = []
        for i in range(0, 9, 3):
            begin, guest, end = stamps[i:i+3]
            require(begin < end, "clock moved backwards")
            bounds.append((begin - guest, end - guest))
        samples.append(bounds)
    return [(min(a[0], b[0]), max(a[1], b[1])) for a, b in zip(*samples)]


def prompts(root, count):
    from PIL import Image

    log = (root / "client.log").read_text()
    server = (root / "server.log").read_text()
    require((root / "trial.done").read_text().strip() == "0" and "PASS" in log
            and "Device: cuda:0 NVIDIA GeForce RTX 3080" in server, "incomplete CUDA run")
    rows = re.findall(r"^(\d+) (trial_\d+_\.png) [\d.]+ [\d.]+ ([a-f0-9]{64})$", log, re.M)
    times = re.findall(r"Prompt executed in ([\d.]+) seconds", server)
    require(len(rows) == len(times) == count, "missing image")
    results = {}
    for i, ((seed, name, digest), seconds) in enumerate(zip(rows, times)):
        require(int(seed) == 104+i and float(seconds) > 0, "invalid prompt sequence")
        with Image.open(root / "output" / name) as image:
            pixels = image.convert("RGB").tobytes()
            require(image.size == (512, 512) and hashlib.sha256(pixels).hexdigest() == digest,
                    "image mismatch")
        results[int(seed)] = (digest, float(seconds))
    require(len({row[0] for row in results.values()}) == count, "duplicate image")
    return results


def video_window(host, media):
    video = (host / "media").read_text()
    frames = [(int(n), float(t)) for n, t in re.findall(r"^frame=(\d+) ([\d.]+)$", video, re.M)]
    require(len(frames) >= 2 and frames[-1][0] == 2400 and all(x in video for x in (
        "progress=end", "codec_name=h264", "width=1920", "height=1080",
        "r_frame_rate=60/1", "frames 2400 distinct 2400")), "transcode failed")
    for (a, t), (b, u) in zip(frames, frames[1:]):
        require(a < b and 0 < u-t < 2, "gap in video progress")
    return frames[0][1] + media[1], frames[-1][1] + media[0]


def prompt_windows(root, idle, count):
    actual = prompts(root, count)
    require(all(actual[k][0] == row[0] for k, row in idle.items()), "changed reference pixels")
    events = re.findall(r"^(begin|end) (\d+) ([\d.]+)$", (root / "client.log").read_text(), re.M)
    require([(op, int(k)) for op, k, _ in events] ==
            [(op, k) for k in actual for op in ("begin", "end")], "missing events")
    stamps = [float(t) for _, _, t in events]
    require(all(a < b for a, b in zip(stamps, stamps[1:])), "invalid prompt times")
    return actual, list(zip(stamps[::2], stamps[1::2]))


def check_images(root, idle, ai, left, right):
    actual, windows = prompt_windows(root, idle, 16)
    common = [k for k, (a, b) in zip(actual, windows)
              if k in idle and a + ai[0] > left and b + ai[1] < right]
    require(common, "no comparable prompt inside the measurement window")
    print(root.name, "matched seeds under load", common)
    print("median seconds idle, loaded", *(statistics.median(d[k][1] for k in common)
                                          for d in (idle, actual)))


def usage(host, left, right, video):
    # split106 sampled /proc/stat and three QEMU processes at 100 ticks/s.
    rows = [list(map(float, line.split())) for line in (host / "samples").read_text().splitlines()]
    window = [r for r in rows if left < r[0] < right]
    require(len(window) >= 2 and all(len(r) == 11 for r in window), "missing samples")
    first, last = window[0], window[-1]
    require(first[0] - left < .5 and right - last[0] < .5 and
            all(0 < b[0] - a[0] < .5 for a, b in zip(window, window[1:])), "sample gap")
    require(all(r[3] == int(video) for r in window), "unexpected encoder count")
    duration = last[0] - first[0]
    cores = [round((last[i] - first[i]) / (100 * duration), 2) for i in (6, 8, 9, 10)]
    pressure = (last[7] - first[7]) / (1e4 * duration)
    return round(duration, 2), statistics.median(r[1] for r in window), cores, round(pressure, 2)


def report(root, idle, peers="both"):
    host = root / "host"
    require((host / "trial.done").read_text().strip() == "0", "host trial failed")
    desktop, ai, media = clock_bounds(host)
    gl = (host / "desktop").read_text()
    require(re.search(r"GL_RENDERER:\s+NVIDIA GeForce RTX 3080", gl), "wrong renderer")
    start, stop = map(float, re.findall(r"^(\d{10}\.\d+)$", gl, re.M))
    left, right = start + desktop[1], stop + desktop[0]
    video = peers in ("video", "both")
    inference = peers in ("ai", "both")
    require((host / "media").exists() == video, "unexpected media configuration")
    require((root / "client.log").exists() == inference, "unexpected AI configuration")
    if video:
        first, last = video_window(host, media)
        left, right = max(first, left), min(last, right)
    require(left < right, "no common measurement window")
    if inference:
        check_images(root, idle, ai, left, right)
    print("GL fps", re.search(r"FPS: (\d+)", gl)[1], re.search(r"^frames .+$", gl, re.M)[0])
    if (host / "samples").exists():
        seconds, mhz, cores, pressure = usage(host, left, right, video)
        print("sampled seconds", seconds, "median graphics MHz", mhz)
        print("CPU cores host/desktop/AI/media", cores, "CPU pressure %", pressure)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--peers", choices=("idle", "video", "ai", "both"), default="both")
    parser.add_argument("idle", type=Path)
    parser.add_argument("trials", type=Path, nargs="+")
    args = parser.parse_args()
    baseline = prompts(args.idle, 12)
    for trial in args.trials:
        report(trial, baseline, args.peers)
