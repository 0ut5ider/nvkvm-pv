# ABOUTME: Check color changes after each synthetic space key on the RDP client.
# ABOUTME: Measure local elapsed time including X11 input and capture costs.
import statistics, subprocess, time
from PIL import ImageGrab

def input_event(*args):
    subprocess.run(["xdotool", *args], check=True)
def wait_color(target, seconds):
    deadline = time.monotonic() + seconds
    while True:
        image = ImageGrab.grab(xdisplay=None)
        pixels = [image.getpixel(p) for p in [(240,200),(900,600),(1000,180)]]
        if all(abs(a-b)<15 for pixel in pixels for a,b in zip(pixel,target)):
            return
        if time.monotonic()>deadline:
            image.save("unexpected.png")
            raise SystemExit(f"Expected {target}, saw {pixels}")
        time.sleep(.003)
blue, orange = (32,96,224),(240,96,32)
wait_color(blue,16)
input_event("mousemove","500","400","click","1")
times=[]
for i in range(30):
    start=time.monotonic()
    input_event("key","--delay","1","space")
    wait_color(orange if i%2==0 else blue,4)
    times.append(round((time.monotonic()-start)*1000,1))
    print(i+1,times[-1],flush=True)
    time.sleep(.15)
print("ms min median p95 max",min(times),statistics.median(times),sorted(times)[28],max(times))
print("PASS")
