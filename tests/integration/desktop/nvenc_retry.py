#!/usr/bin/env python3
# ABOUTME: Measure one fresh-process retry of NVENC startup failures on replayable input.
# ABOUTME: Verify decoded frames and retain first-attempt failures separately.
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile
import time

SOURCE = "testsrc2=size=1280x720:rate=60:duration=1"
FFMPEG = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror"]
ENCODE = FFMPEG + ["-f", "lavfi", "-i", SOURCE, "-c:v", "h264_nvenc",
                   "-preset", "p4", "-b:v", "5M", "-f", "h264", "pipe:1"]
DECODE = FFMPEG + ["-f", "h264", "-i", "pipe:0", "-f", "lavfi", "-i", SOURCE.removesuffix(":duration=1"),
                   "-filter_complex", "[0:v]setpts=N/(60*TB)[decoded];"
                   "[decoded][1:v]psnr=stats_file=-:shortest=1",
                   "-f", "null", "-"]
ERROR = b"InitializeEncoder failed: generic error (20)"
MEMORY_ERROR = b"InitializeEncoder failed: out of memory (10)"
LOW_LATENCY = FFMPEG + ["-f", "lavfi", "-i", SOURCE, "-c:v", "h264_nvenc",
                       "-preset", "p4", "-tune", "ll", "-bf", "0", "-delay", "0",
                       "-g", "60", "-b:v", "6M", "-f", "h264", "pipe:1"]


def verify(data):
    lines = subprocess.run(DECODE, input=data, capture_output=True,
                           timeout=30, check=True).stdout.splitlines()
    scores = []
    for number, line in enumerate(lines, 1):
        fields = dict(field.split(b":", 1) for field in line.split())
        if int(fields[b"n"]) != number:
            raise ValueError("Nonsequential frame number")
        scores.append(float(fields[b"psnr_avg"]))
    if len(scores) != 60 or not all(math.isfinite(s) and s >= 25 for s in scores):
        raise ValueError(f"Unexpected decoded content: {scores}")
    return min(scores)


def trial(folder, job, low_latency=False):
    command = LOW_LATENCY if low_latency else ENCODE
    for attempt in (1, 2):
        start = time.monotonic()
        proc = subprocess.run(command, capture_output=True, timeout=40)
        record = dict(job=job, attempt=attempt, seconds=time.monotonic() - start,
                      rc=proc.returncode, size=len(proc.stdout))
        if proc.returncode:
            with (folder / f"{job}-{attempt}.log").open("xb") as out:
                out.write(proc.stderr)
            empty_failure = proc.returncode > 0 and not proc.stdout
            record["error20"] = empty_failure and ERROR in proc.stderr
            record["error10"] = empty_failure and MEMORY_ERROR in proc.stderr
            # The observed slow failures take at least ten seconds. A fast
            # allocation failure has no such evidence of a timeout.
            retryable = record["error20"] or (
                low_latency and record["error10"] and record["seconds"] >= 10)
            print(json.dumps(record), flush=True)
            if retryable and attempt == 1:
                continue
            raise RuntimeError(f"Encode failed on job {job}, attempt {attempt}")
        if not proc.stdout:
            raise ValueError("Missing H.264 data")
        record["sha256"] = hashlib.sha256(proc.stdout).hexdigest()
        record["min_psnr"] = verify(proc.stdout)
        print(json.dumps(record), flush=True)
        return attempt


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, required=True)
    parser.add_argument("--low-latency", action="store_true",
                        help="test the 6 Mbit/s preset and retry slow initialization error 10")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("specify a positive job count")
    directory = Path(tempfile.mkdtemp(dir="/var/tmp", prefix="nv-retry."))
    print(directory, flush=True)
    retries = sum(trial(directory, i, args.low_latency) == 2 for i in range(1, args.jobs + 1))
    print(f"verified={args.jobs} recovered={retries}", flush=True)
