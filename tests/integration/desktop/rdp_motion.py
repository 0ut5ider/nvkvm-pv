# ABOUTME: Sample a private FreeRDP window and count visible changes below the panel.
# ABOUTME: Keep timestamps and changed pixel counts for comparison to guest activity.
from PIL import ImageChops, ImageGrab
import time

start = time.monotonic()
previous = None
with open("changes.tsv", "x") as log:
    while time.monotonic() - start < 46:
        begin = time.monotonic()
        image = ImageGrab.grab(xdisplay=None)
        stamp = time.time()
        if image.size != (1280, 720):
            raise SystemExit(f"unexpected client size {image.size}")
        current = image.crop((0, 80, 1280, 720)).convert("L")
        if previous is not None:
            hist = ImageChops.difference(current, previous).histogram()
            print(f"{stamp:.6f}", sum(hist[8:]), file=log, flush=True)
        else:
            open("ready", "x").close()
        previous = current
        time.sleep(max(0, begin + 0.01 - time.monotonic()))
