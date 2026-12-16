# ABOUTME: Compare click and key response times across private RDP reconnects.
# ABOUTME: Bound overlap with individual ComfyUI jobs using both guest clocks.
import argparse
from math import ceil
from pathlib import Path
import re
from statistics import median

from comfy_mixed import clock_bounds, prompt_windows, prompts, require
from rdp_rejoin import check_sessions


def summary(times):
    return [round(x, 2) for x in (median(times), sorted(times)[ceil(.95*len(times))-1],
                                 max(times))]


def within(start, stop, viewer, jobs, ai):
    return any(begin + ai[1] < start + viewer[0] and stop + viewer[1] < end + ai[0]
               for begin, end in jobs)


def inputs(log):
    rows = re.findall(r"^event (\d+) (\d+) (\d+)\n(\d+) (\d+\.\d+)$", log, re.M)
    require(len(rows) == 90, "missing timed inputs")
    previous = 0
    for i, (index, start, end, number, elapsed) in enumerate(rows):
        require(index == number and int(index) == i % 30 + 1, "wrong input sequence")
        start, end, elapsed = int(start), int(end), float(elapsed)
        require(previous < start < end and elapsed > 0 and abs((end-start)/1e6-elapsed) < 2,
                "inconsistent response clocks")
        previous = end
        yield start/1e9, end/1e9, elapsed


def trial(root, baseline):
    check_sessions(root, 3)
    require("GSK_RENDERER=vulkan" in (root / "server.sh").read_text(), "missing Vulkan")
    events = list(inputs((root / "result.log").read_text()))
    times = [t for _, _, t in events]
    print(root.name, "median/p95/max ms", summary(times))
    if baseline is None:
        require(not (root / "ai").exists(), "unexpected AI logs")
        return times, []
    _, ai, viewer = clock_bounds(root)
    _, jobs = prompt_windows(root / "ai", baseline, 22)
    require(jobs[0][0]+ai[1] < events[0][0]+viewer[0] and
            events[-1][1]+viewer[1] < jobs[-1][1]+ai[0], "generation batch too short")
    matched = [t for a, b, t in events if within(a, b, viewer, jobs, ai)]
    require(matched, "no inputs confirmed within a request")
    print("inside one prompt", len(matched), summary(matched))
    return times, matched


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    require((args.root / "batch.done").read_text().strip() == "0", "batch failed")
    reference = prompts(args.reference, 12)
    groups = {"idle": [], "busy": [], "inside": []}
    for name in ("idle109", "busy109", "busy109b", "idle109b"):
        mode = "busy" if name.startswith("busy") else "idle"
        times, matched = trial(args.root / name, reference if mode == "busy" else None)
        groups[mode].extend(times)
        groups["inside"].extend(matched)
    for label, values in groups.items():
        print(label, len(values), summary(values))
