# ABOUTME: Verify direct FreeRDP input through each replacement Weston seat.
# ABOUTME: Match application state and client responses during CUDA inference.
from pathlib import Path
import re
from statistics import median
import sys

from generation_stream import check_answers


def check_sessions(root, sessions):
    def read(name):
        return (root / name).read_text()

    if sessions < 2 or any(read(name + ".done").strip() != "0"
                           for name in ("trial", "server")):
        raise ValueError("missing successful reconnect")
    if "GL renderer: NVIDIA GeForce RTX 3080" not in read("weston.log"):
        raise ValueError("unexpected compositor")
    trace = read("wayland.log")
    # Xwayland can bind the same seat again after the GLX probe exits.
    bindings = re.split(r'\.bind\((\d+), "wl_seat",', trace)
    seats = []
    previous_id = None
    for seat_id, segment in zip(bindings[1::2], bindings[2::2]):
        if seat_id != previous_id:
            seats.append("")
        seats[-1] += segment
        previous_id = seat_id
    if len(seats) != sessions:
        raise ValueError("missing seat binding")
    result = read("result.log")
    stamps = re.findall(r"^(\d{10}\.\d+)$", result, re.M)
    if len(stamps) != 2*sessions or result.splitlines().count("PASS") != sessions:
        raise ValueError("incomplete client sessions")
    app = ["0 #2060e0"]
    previous = 0
    for i, seat in enumerate(seats):
        events = re.findall(r"\.(button|key)\(\d+, \d+, (\d+), ([01])\)", seat)
        # The first connection also sends two Tab releases before the first click.
        if i == 0 and events[:2] == [("key", "15", "0")] * 2:
            events = events[2:]
        if events != [("button", "272", "1"), ("button", "272", "0"),
                      ("key", "57", "1"), ("key", "57", "0")] * 15:
            raise ValueError("unexpected pointer or keyboard sequence")
        start, stop = stamps[2*i:2*i+2]
        if not previous < float(start) < float(stop):
            raise ValueError("invalid session times")
        previous = float(stop)
        block = result.split(start)[1].split(stop)[0]
        rows = re.findall(r"^(\d+) (\d+\.\d+)$", block, re.M)
        if [int(n) for n, _ in rows] != list(range(1, 31)) or "PASS" not in block:
            raise ValueError("missing responses")
        times = [float(ms) for _, ms in rows]
        print(i+1, "click/key median ms", median(times[::2]), median(times[1::2]),
              "combined median/p95", median(times), sorted(times)[28])
        for n in range(i*30, i*30+30, 2):
            app.extend(["click 500.0 400.0", f"{n+1} #f06020", "key 32", f"{n+2} #2060e0"])
    output = read("app.log")
    if "GSK_RENDERER=vulkan" in read("server.sh"):
        devices = re.findall(r"^Vulkan Device \d+:\n    (.+)$", output, re.M)
        if devices != ["NVIDIA GeForce RTX 3080 (Discrete GPU)"]:
            raise ValueError("unexpected Vulkan devices")
        expected = [f"{n} GskVulkanRenderer" for n in range(1, sessions*30+1)]
        if read("render.log").splitlines() != expected:
            raise ValueError("missing GTK Vulkan responses")
        output = "\n".join(line for line in output.splitlines()
                           if not line.startswith(("Extension available:", "Vulkan Device ", "    ")))
    actual = [line for line in output.splitlines()
              if line and "dbind-WARNING" not in line]
    if actual != app:
        raise ValueError("application state did not continue across reconnects")
    return float(stamps[0]), float(stamps[-1])


def check(root, sessions, jobs=6):
    start, stop = check_sessions(root, sessions)
    if (root / "peer.done").read_text().strip() != "0":
        raise ValueError("inference peer failed")
    print("Qwen jobs within client span including disconnects",
          check_answers((root / "peer.log").read_text(), jobs, start+1, stop-1))


if __name__ == "__main__":
    check(Path(sys.argv[1]), int(sys.argv[2]))
