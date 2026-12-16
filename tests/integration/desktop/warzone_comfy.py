# ABOUTME: Compare Warzone menu input and motion with idle or busy AI peers.
# ABOUTME: Separate game buffer submissions from changed screen samples at the viewer.
import argparse
from math import ceil
from pathlib import Path
import re
from statistics import median

from comfy_mixed import clock_bounds, prompts, prompt_windows, require
from rdp_game_rejoin import check_game


SCHEDULES = [[11, 15, 17, 21], [2, 6, 8, 12], [2, 6, 8, 12]]
BEGIN, END = 1, 3.9


def submissions(game):
    surface, = re.findall(r"get_xdg_surface\(new id xdg_surface#\d+, wl_surface#(\d+)\)", game)
    pending = False
    times = []
    for stamp, action, args in re.findall(
            rf"^\[\s*([\d.]+)\].*? -> wl_surface#{surface}\.(attach|commit)\((.*)\)", game, re.M):
        if action == "attach":
            pending = args.startswith("wl_buffer#")
        elif pending:
            times.append(float(stamp)/1000)
            pending = False
    keys = [float(s)/1000 for s in re.findall(
        r"^\[\s*([\d.]+)\].*?wl_keyboard#\d+\.key\(\d+, \d+, 1, 1\)", game, re.M)]
    require(len(keys) == 12, "missing game keys")
    return times, keys


def viewer(root, index):
    rows = [line.split() for line in (root / f"events{index}.tsv").read_text().splitlines()]
    frames = [(float(r[1]), r[-1]) for r in rows if r[0] == "frame"]
    keys = [float(r[1]) for r in rows if r[0] == "key"]
    hashes = [line.split() for line in (root / f"motion{index}.tsv").read_text().splitlines()]
    require([float(t) for t, _ in hashes] == [t for t, _ in frames], "missing viewer samples")
    changes = [float(t) for (_, a), (t, b) in zip(hashes, hashes[1:]) if a != b]
    return frames, keys, changes


def intervals(times, key):
    # Omit the first second of the menu animation and stop before the pause.
    stamps = [t for t in times if key+BEGIN <= t < key+END]
    require(len(stamps) >= 2, "no measurable motion")
    gaps = [(b-a)*1000 for a, b in zip(stamps, stamps[1:])]
    require(min(gaps) > 0, "unordered samples")
    return gaps


def stats(values):
    return [round(n, 2) for n in (median(values), sorted(values)[ceil(.95*len(values))-1],
                                  max(values))]


def trial(root, reference):
    start, stop, delays = check_game(root, SCHEDULES)
    require("GL renderer: NVIDIA GeForce RTX 3080" in (root / "weston.log").read_text(),
            "unexpected Weston renderer")
    if reference is not None:
        _, ai, client = clock_bounds(root)
        _, jobs = prompt_windows(root / "ai", reference, 38)
        require(jobs[0][0]+ai[1] < start+client[0] and stop+client[1] < jobs[-1][1]+ai[0],
                "generation batch does not cover viewer")
    else:
        require(not (root / "ai").exists(), "unexpected AI output")
    commits, game_keys = submissions((root / "game.log").read_text())
    result = dict(menu=delays, resume=delays[::2], pause=delays[1::2],
                  game=[], viewer=[], polling=[])
    for i in range(3):
        frames, keys, changes = viewer(root, i+1)
        for n in (0, 2):
            key = keys[n]
            before = [s for t, s in frames if key-.3 < t < key]
            require(before and set(before) == {"paused"}, "expected a resume key")
            states = [s for t, s in frames if key+BEGIN <= t < key+END]
            require(states and set(states) == {"playing"}, "unstable play interval")
            result["game"].extend(intervals(commits, game_keys[i*4+n]))
            result["viewer"].extend(intervals(changes, key))
            result["polling"].extend(intervals([t for t, _ in frames], key))
    print(root.name, {name: stats(values) for name, values in result.items()})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    require((args.root / "batch.done").read_text().strip() == "0", "batch failed")
    baseline = prompts(args.reference, 12)
    for mode in ("idle", "busy"):
        runs = [trial(args.root / (mode+"110"+suffix), baseline if mode == "busy" else None)
                for suffix in ("", "b")]
        for metric in runs[0]:
            values = runs[0][metric] + runs[1][metric]
            print(mode, metric, len(values), "median/p95/max ms", stats(values))
            if metric in ("game", "viewer"):
                # Each of the six windows per run has one more sample than gaps.
                count = len(values) + 6*len(runs)
                print(mode, metric, "updates/s", round(count/(6*len(runs)*(END-BEGIN)), 2))
