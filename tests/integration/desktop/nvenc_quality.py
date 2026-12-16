# ABOUTME: Compare a completed NVENC recording with the original 1080p60 pattern.
# ABOUTME: Use decoded frame order to avoid Matroska timestamp rounding.
import argparse
import math
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("--seconds", type=int, required=True)
args = parser.parse_args()
if not 1 <= args.seconds <= 600:
    parser.error("expected 1 to 600 seconds")
reference = "testsrc2=size=1920x1080:rate=60"
command = [
    "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror",
    "-i", "stream.mkv", "-f", "lavfi", "-i", reference,
    "-filter_complex", "[0:v]settb=1/60,setpts=N[decoded];"
    "[decoded][1:v]psnr=stats_file=-:shortest=1", "-f", "null", "-",
]
scores = []
with open("psnr.log", "xb") as output:
    subprocess.run(command, stdout=output, check=True, timeout=2 * args.seconds + 60)
with open("psnr.log") as source:
    for i, line in enumerate(source, 1):
        values = dict(field.split(":", 1) for field in line.split())
        score = float(values["psnr_avg"])
        if int(values["n"]) != i or not math.isfinite(score) or score < 25:
            raise SystemExit(f"bad frame {i}: {line}")
        scores.append(score)
if len(scores) != 60 * args.seconds:
    raise SystemExit(f"unexpected frame count: {len(scores)}")
print("frames", len(scores), "minimum average PSNR dB", min(scores))
