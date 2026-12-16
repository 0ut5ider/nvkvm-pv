# ABOUTME: Start independent H.264 sessions while a peer records a paced stream.
# ABOUTME: Keep timestamps and FFmpeg logs for checking overlap across guest clocks.
import time
from pathlib import Path
from nvenc_start import attempt

if __name__ == "__main__":
    failures = 0
    for i in range(1, 101):
        print("begin", i, time.time(), flush=True)
        if not attempt(Path("."), i, "h264_nvenc", False):
            failures += 1
    print("failures", failures)
    raise SystemExit(int(bool(failures)))
