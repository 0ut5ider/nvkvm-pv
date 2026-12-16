# ABOUTME: Observe a dedicated 1080p FreeRDP display during menu toggles.
# ABOUTME: Store a grayscale time series and key timestamps on the same client clock.
import subprocess
import time
from PIL import ImageGrab

def grab():
    frame = ImageGrab.grab(xdisplay=None)
    if frame.size != (1920, 1080):
        raise SystemExit(f"Unexpected resolution {frame.size}")
    return frame

schedule = [7, 9, 11, 13, 19, 21, 23, 25, 27, 29, 36, 38, 40, 42]
grab()

with open("menu.raw", "xb") as data, open("events.tsv", "x") as log:
    start = time.monotonic()
    open("ready", "x").close()
    while time.monotonic() - start < 47:
        elapsed = time.monotonic() - start
        if schedule and elapsed >= schedule[0]:
            print("key", elapsed, time.time(), schedule.pop(0), file=log, flush=True)
            subprocess.run(["xdotool", "key", "--delay", "1", "Escape"], check=True)
        frame = grab()
        print("frame", time.monotonic() - start, time.time(), file=log)
        data.write(frame.convert("L").resize((480, 270)).tobytes())
