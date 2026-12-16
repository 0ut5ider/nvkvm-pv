# ABOUTME: Compare paced local H.264 playback with the independent software decode.
# ABOUTME: Check GPU activity and workload overlap without a live video sender.
import argparse
from pathlib import Path
import re

from comfy_mixed import clock_bounds, require
from warzone_stream import check_overlap, pauses, screen_changes, verify_decoder, verify_frames


SHA = "76f9f725f69c477f86122cf06f49e638dde53d82237f748fb48444fbeceb53d1"


def check_encoder(log, start, stop, desktop, media):
    rows = re.findall(r"^([\d.]+) frame=(\d+)$", log, re.M)
    samples = [(float(t), int(n)) for t, n in rows]
    require(samples, "missing encoder progress")
    advanced = samples[0][0]
    for (a, i), (b, j) in zip(samples, samples[1:]):
        require(0 < b-a < 2 and i <= j, "encoder progress gap")
        require(b-advanced < 2, f"encoder stalled at frame {i}")
        if j > i:
            advanced = b
    require(samples[-1][1] == 3600, "incomplete encode")
    require(samples[0][0]+desktop[1] < start+media[0]
            and samples[-1][0]+desktop[0] > stop+media[1], "partial encoder overlap")


def report(root, reference, mode):
    def read(name):
        return (root / name).read_text()

    log = read("result.log")
    require(read("trial.done").strip() == "0" and "Traceback" not in log, "failed playback")
    require(SHA in read("run") and "../live.ts: OK" in log and "enp6s0" not in log,
            "unexpected source")
    require("Geometry: 1920x1080" in log and "-re -f mpegts" in read("viewer.py"),
            "unexpected playback configuration")
    decoder = "h264" if mode == "software" else "cuda"
    verify_decoder(decoder, read("viewer.py"), read("decode.log"))
    require("2564 frames decoded; 0 decode errors;" in read("decode.log"), "decode failure")
    rows = [line.split() for line in read("frames").splitlines()]
    hashes = [line.split()[-1] for line in reference.read_text().splitlines() if line.startswith("0,")]
    verify_frames(None, hashes, rows, 2564)
    ticks = [float(row[1]) for row in rows]
    require([int(row[0]) for row in rows] == list(range(2564)), "unordered frames")
    gaps = [b-a for a, b in zip(ticks, ticks[1:])]
    require(min(gaps) > 0, "unordered frame times")
    gpu = [int(line.split()[-2]) for line in read("gpu.log").splitlines()[1:]]
    require(len(gpu) >= 60 and (max(gpu) > 0) == (decoder == "cuda"), "unexpected GPU activity")
    _, _, changes = screen_changes([line.split() for line in read("screen.log").splitlines()], [])
    require(len(changes) > 1, "static screen")
    print(root.name, "matched", len(rows), "duration", round(ticks[-1], 2),
          "max gap ms", round(max(gaps)*1000, 2), "peak decoder %", max(gpu),
          "I/O pauses", pauses(read("receiver.trace").splitlines()))
    require((root / "ai").exists() == ("ai" in mode), "unexpected AI configuration")
    require((root / "encoder").exists() == ("encode" in mode), "unexpected encoder configuration")
    if "ai" in mode:
        check_overlap(root, root.parent.parent / "comfy104/b104", log)
    if "encode" in mode:
        desktop, _, media = clock_bounds(root)
        start = float(re.search(r"^first ([\d.]+)$", log, re.M)[1])
        end = float(re.search(r"^last ([\d.]+) ", log, re.M)[1])
        check_encoder(read("encoder/progress"), start, end, desktop, media)
        if (root / "encoder/service.log").exists():
            require("Result=success" in read("encoder/service.log"), "encoder service failed")
        require(read("encoder/trial.done").strip() == "0" and "h264_nvenc" in read("encoder/encode.log"),
                "failed NVENC peer")
    print("PASS", mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("trial", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("mode", choices=["software", "idle", "ai", "encode", "ai-encode"])
    args = parser.parse_args()
    report(args.trial, args.reference, args.mode)
