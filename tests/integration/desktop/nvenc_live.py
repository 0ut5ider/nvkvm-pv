# ABOUTME: Record packet delivery times for a paced 1080p60 NVENC stream.
# ABOUTME: Verify each presentation timestamp and decode the parallel recording.
import argparse
import statistics
import subprocess
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--seconds", type=int, required=True)
args = parser.parse_args()
if not 1 <= args.seconds <= 600:
    parser.error("expected 1 to 600 seconds")
frames = args.seconds * 60
cmd = [
    "timeout", "-k", "4", str(args.seconds * 2 + 40),
    "ffmpeg", "-nostdin", "-n", "-v", "info", "-nostats", "-hide_banner",
    "-re", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=60",
    "-map", "0:v", "-frames:v", str(frames), "-c:v", "h264_nvenc",
    "-preset", "p4", "-tune", "ll", "-bf", "0", "-delay", "0",
    "-b:v", "10M", "-g", "60", "-flags", "+global_header", "-f", "tee",
    "[f=framecrc:flush_packets=1]pipe:1|[f=matroska]stream.mkv",
]
stamps = []
with open("encode.log", "xb") as log, open("packets.tsv", "x", buffering=1) as out:
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log) as process:
        # Timestamp the delivery of each packet report to this process.
        # The encoder and the FFmpeg pipe can both contribute to a gap.
        for line in process.stdout:
            stamp = time.monotonic_ns()
            if line.startswith(b"#"):
                continue
            stream, dts, pts, duration, size, *_ = line.split(b",")
            actual = int(stream), int(dts), int(pts), int(duration)
            expected = 0, len(stamps), len(stamps), 1
            if actual != expected or int(size) <= 0:
                raise SystemExit(f"unexpected packet {line!r}")
            print(len(stamps), time.time_ns(), stamp, int(size), file=out)
            stamps.append(stamp)
        if process.wait() or len(stamps) != frames:
            raise SystemExit(f"encoder exit {process.returncode}, {len(stamps)}/{frames} packets")
gaps = [(b-a)/1e6 for a,b in zip(stamps, stamps[1:])]
print("packets", frames, "span_s", (stamps[-1]-stamps[0])/1e9,
      "median_ms", statistics.median(gaps), "p95_ms", statistics.quantiles(gaps,n=100)[94],
      "max_ms", max(gaps), "over_100ms", sum(g > 100 for g in gaps))
subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-xerror", "-i", "stream.mkv",
                "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-f", "framemd5", "decode.md5"],
               check=True, timeout=args.seconds + 60)
rows = [line for line in Path("decode.md5").read_text().splitlines() if line.startswith("0,")]
if len(rows) != frames or any(int(row.split(",")[2]) != i for i, row in enumerate(rows)):
    raise SystemExit("wrong decoded count or presentation timestamps")
print("decoded", len(rows), "distinct", len({line.split(",")[5] for line in rows}))
