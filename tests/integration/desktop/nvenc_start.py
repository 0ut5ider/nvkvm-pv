#!/usr/bin/env python3
# ABOUTME: Compare NVENC input paths or codecs with one encoded frame per process.
# ABOUTME: Separate startup and post-output activity in the CPU and interrupt trace.
import argparse
import os
from pathlib import Path
import re
import resource
import subprocess
import tempfile
import time


def interrupts():
    lines = Path("/proc/interrupts").read_text().splitlines()
    cpus = len(lines[0].split())
    counts = {}
    for line in lines[1:]:
        if "nvkvm-" not in line:
            continue
        fields = line.split()
        queue = fields[-1].split("nvkvm-")[-1]
        if queue in counts:
            raise RuntimeError("Expected one virtual GPU")
        counts[queue] = sum(map(int, fields[1:1 + cpus]))
    return tuple(counts[key] for key in ("tx", "rx", "evt"))


def threads(pid):
    for task in Path("/proc", str(pid), "task").glob("*"):
        try:
            name = (task / "comm").read_text().strip()
            stat = (task / "stat").read_text().rsplit(")", 1)[1].split()
            wait = (task / "wchan").read_text().strip()
        except (FileNotFoundError, ProcessLookupError):
            # A task can exit before open (ENOENT) or during read (ESRCH).
            continue
        # Fields 14 and 15 are user and system ticks. The suffix starts at 3.
        ticks = int(stat[11]) + int(stat[12])
        yield f"{task.name}/{name}/{stat[0]}/{wait}/{ticks}"


PACKET = re.compile(r"\b1 frames encoded; 1 packets muxed")


def stage(text):
    if PACKET.search(text):
        return "muxed"
    if "Output #0" in text:
        return "opened"
    if "supports NVENC" in text or "Using input frames context" in text:
        return "init"
    return "before"


def attempt(directory, number, codec, upload):
    args = ["ffmpeg", "-nostdin", "-v", "verbose", "-hide_banner"]
    if upload:
        args += ["-init_hw_device", "cuda=gpu:0", "-filter_hw_device", "gpu"]
    args += ["-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=60"]
    if upload:
        args += ["-vf", "hwupload"]
    args += ["-frames:v", "1", "-c:v", codec, "-preset", "p4", "-f", "null", "-"]
    log = directory / f"{number}.log"
    initial = interrupts()
    cpu = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
    muxed = None
    begin = time.monotonic()
    with log.open("xb") as out, (directory / f"{number}.samples").open("x") as samples:
        with subprocess.Popen(args, stdout=out, stderr=out) as child:
            while child.poll() is None:
                elapsed = time.monotonic() - begin
                if elapsed > 40:
                    child.kill()
                    raise SystemExit(f"watchdog on start {number}")
                delta = [a - b for a, b in zip(interrupts(), initial)]
                state = stage(log.read_text(errors="replace"))
                if state == "muxed" and muxed is None:
                    muxed = elapsed
                print(round(elapsed, 3), state, *delta, *threads(child.pid), file=samples)
                time.sleep(0.1)
    elapsed = time.monotonic() - begin
    cpu = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - cpu
    text = log.read_text(errors="replace")
    mode = "cuda" if upload else "cpu"
    tail = "unobserved" if muxed is None else f"{elapsed - muxed:.3f}"
    print(number, mode, child.returncode, round(elapsed, 3), codec,
          f"user_s={cpu:.3f}", f"after_mux_s={tail}", flush=True)
    if child.returncode:
        for line in text.splitlines():
            if "InitializeEncoder failed" in line:
                print(line, flush=True)
                return False
        raise SystemExit(f"unexpected FFmpeg failure in {log}")
    if not PACKET.search(text):
        raise SystemExit(f"missing output in {log}")
    if upload and "Using input frames context (format cuda)" not in text:
        raise SystemExit(f"missing CUDA input in {log}")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--blocks", type=int, default=24)
    parser.add_argument("--compare", choices=("input", "codec"), default="input")
    options = parser.parse_args()
    if options.blocks < 1:
        parser.error("specify at least one block")
    folder = Path(tempfile.mkdtemp(dir="/var/tmp", prefix="nvstart."))
    print(folder, "ticks/s", os.sysconf("SC_CLK_TCK"), flush=True)
    failures = 0
    for i in range(1, 4 * options.blocks + 1):
        alternate = i % 4 in (2, 3)
        codec = "hevc_nvenc" if alternate and options.compare == "codec" else "h264_nvenc"
        if not attempt(folder, i, codec, alternate and options.compare == "input"):
            failures += 1
    print("failures", failures)
    raise SystemExit(int(bool(failures)))
