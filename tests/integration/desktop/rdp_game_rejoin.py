# ABOUTME: Check Warzone 2100 Vulkan input across two direct FreeRDP reconnects.
# ABOUTME: Match Wayland events to client menu changes and concurrent CUDA work.
from pathlib import Path
import re
import sys

from generation_stream import check_answers


def classify(menu, banner):
    if menu < 63 and banner < 46:
        return "paused"
    if menu > 70 and banner > 51:
        return "playing"
    return "transition"


def responses(log, schedule):
    keys, frames = [], []
    previous = -1
    for line in log.splitlines():
        kind, seconds, stamp, *extra = line.split()
        t = float(seconds)
        if not t > previous:
            raise ValueError("non-monotonic client samples")
        previous = t
        if kind == "key":
            keys.append((t, int(extra[0])))
        elif kind == "frame":
            menu, banner, state = extra
            if not (0 <= float(menu) <= 255 and 0 <= float(banner) <= 255):
                raise ValueError("invalid luminance")
            if classify(float(menu), float(banner)) != state:
                raise ValueError("incorrect frame classification")
            frames.append((t, float(stamp), state))
        else:
            raise ValueError("unknown sample")
    if [n for t, n in keys] != schedule or any(not n <= t < n+.3 for t, n in keys):
        raise ValueError("missing key event")
    delays = []
    for t, n in keys:
        before = [s for a, _, s in frames if t-.3 < a < t]
        after = [(a, s) for a, _, s in frames if t < a < t+1.8]
        if len(before) < 3 or len(set(before)) != 1 or before[0] == "transition":
            raise ValueError(f"unstable baseline at {n}")
        target = "paused" if before[0] == "playing" else "playing"
        if not after or after[-1][0] < t+1.6 or after[-1][1] != target:
            raise ValueError(f"no sustained response at {n}")
        delay = next((a-t for i, (a, _) in enumerate(after[:-2])
                      if all(s == target for _, s in after[i:i+3])), None)
        if delay is None:
            raise ValueError(f"no three matching frames at {n}")
        delays.append(round(1000*delay, 1))
    return delays, frames[0][1], frames[-1][1]


def check_game(root, schedules=None):
    def read(name):
        return (root / name).read_text()

    if any(read(name + ".done").strip() != "0" for name in ("server", "trial")):
        raise ValueError("incomplete run")
    game = read("game.log")
    if (game.count("Picking device:") != 1 or "Picking device: NVIDIA GeForce RTX 3080" not in game
            or "Using VMA allocator vulkanApiVersion" not in game
            or "Drawable Size in Pixels (1920, 1080)" not in game
            or "Loading scenario file wrf/cam1/cam1a.gam" not in game
            or "shutting down graphics subsystem" not in game):
        raise ValueError("unexpected renderer, game or shutdown")
    surface, = re.findall(r"get_xdg_surface\(new id xdg_surface#\d+, wl_surface#(\d+)\)", game)
    seats = re.split(r'\.bind\((\d+), "wl_seat",', game)
    if len(seats) != 7 or len(set(seats[1::2])) != 3:
        raise ValueError("expected three distinct seats")
    use_click = "xdotool mousemove 950 530 click 1" in read("run")
    early = "schedule = [7,9,11,13]" in read("measure.py")
    if schedules is None:
        first = [7, 9, 11, 13] if early else [11, 13, 15, 17]
        schedules = [first, [2, 4, 6, 8], [2, 4, 6, 8]]
    results = []
    end = 0
    for i, seat in enumerate(seats[2::2], 1):
        keys = re.findall(r"wl_keyboard#\d+\.key\(\d+, \d+, 1, ([01])\)", seat)
        clicks = re.findall(r"wl_pointer#\d+\.button\(\d+, \d+, 272, ([01])\)", seat)
        if keys != ["1", "0"]*4 or clicks != (["1", "0"] if use_click and i > 1 else []):
            raise ValueError(f"unexpected input on connection {i}")
        if "gained keyboard focus" not in seat:
            raise ValueError(f"no game focus on connection {i}")
        tail = seat.rsplit(".key(", 1)[1]
        attach = f"wl_surface#{surface}.attach(wl_buffer"
        if attach not in tail or f"wl_surface#{surface}.commit(" not in tail.split(attach, 1)[1]:
            raise ValueError("game stopped rendering")
        delays, begin, finish = responses(read(f"events{i}.tsv"), schedules[i-1])
        if begin <= end or finish <= begin:
            raise ValueError("overlapping sessions")
        if i == 1:
            start = begin
        end = finish
        results.extend(delays)
        print(i, "menu ms", delays)
    return start, end, results


def check(root):
    start, end, _ = check_game(root)
    if (root / "peer.done").read_text().strip() != "0":
        raise ValueError("CUDA peer failed")
    print("CUDA jobs within sample span including disconnects",
          check_answers((root / "peer.log").read_text(), 8, start+1, end-1))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
