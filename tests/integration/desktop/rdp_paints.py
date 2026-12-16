# ABOUTME: Compare Weston RDP refresh calls with sampled motion before encoding.
# ABOUTME: Align the same six Warzone play intervals with server Escape events.
import argparse
from pathlib import Path
import re

from comfy_mixed import require
from warzone_comfy import BEGIN, END, SCHEDULES, stats, submissions, trial, viewer


def paints(log):
    keys, rows = [], []
    for line in log.splitlines():
        if line.startswith("escape "):
            keys.append(int(line.split()[1]))
        elif line.startswith("paint "):
            _, begin, ready, send, done, digest, codec = line.split()
            a, b, c, d = map(int, (begin, ready, send, done))
            require(a <= b <= c <= d and (not rows or a >= rows[-1][3]), "bad paint timestamps")
            rows.append((a, b, c, d, int(digest), codec))
    require(len(keys) == 12 and all(a < b for a, b in zip(keys, keys[1:])), "missing Escape")
    require(len({r[5] for r in rows}) == 1, "expected one codec")
    return keys, rows


def pan_counts(root):
    # Arrow keys change the scene under both menu probes. Measure motion only.
    for name in ("server", "trial"):
        require((root / (name+".done")).read_text().strip() == "0", "failed session")
    game = (root / "game.log").read_text()
    require(all(marker in game for marker in (
        "Picking device: NVIDIA GeForce RTX 3080", "Using VMA allocator vulkanApiVersion",
        "Drawable Size in Pixels (1920, 1080)", "Loading scenario file wrf/cam1/cam1a.gam",
        "shutting down graphics subsystem")), "unexpected game")
    keys = re.findall(r"wl_keyboard#\d+\.key\(\d+, \d+, (1|105|106), ([01])\)", game)
    expected = ([1] + [106, 105]*3 + [1])*6
    require(keys == [(str(code), state) for code in expected for state in ("1", "0")],
            "unexpected pan sequence")
    commits, server_keys = submissions(game)
    counts = [0, 0]
    for i, schedule in enumerate(SCHEDULES):
        _, client_keys, changes = viewer(root, i+1)
        require(len(client_keys) == 4 and all(n <= t < n+.3 for t, n in zip(client_keys, schedule)),
                "unexpected client keys")
        for j in (0, 2):
            for k, (times, key) in enumerate(((commits, server_keys[4*i+j]),
                                              (changes, client_keys[j]))):
                count = sum(key+BEGIN <= t < key+END for t in times)
                require(count > 1, "missing pan activity")
                counts[k] += count
    return counts


def report(root, pan=False):
    if pan:
        game, viewer_count = pan_counts(root)
    else:
        result = trial(root, None)
        game, viewer_count = len(result["game"])+6, len(result["viewer"])+6
    require("GL renderer: NVIDIA GeForce RTX 3080" in (root / "weston.log").read_text(),
            "unexpected compositor")
    keys, rows = paints((root / "stdout").read_text())
    selected, changes = [], 0
    for key in keys[::2]:
        window = [i for i, r in enumerate(rows) if BEGIN*1e9 <= r[2]-key < END*1e9]
        require(len(window) > 1, "missing refresh calls")
        require(window[0] > 0, "no preceding refresh")
        selected.extend(rows[i] for i in window)
        changes += sum(rows[i-1][4] != rows[i][4] for i in window)
    seconds = len(keys[::2]) * (END-BEGIN)
    print(root.name, rows[0][5], "calls", len(selected), "changes within windows", changes)
    for label, count in (("game", game), ("refresh", len(selected)),
                         ("changed before encode", changes), ("viewer", viewer_count)):
        print(label, "per second", round(count/seconds, 2))
    for i, label in enumerate(("repaint", "sample", "encode and send")):
        print(label, "median/p95/max ms", stats([(r[i+1]-r[i])/1e6 for r in selected]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pan", action="store_true", help="check six alternating pans per play window")
    parser.add_argument("trials", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.trials:
        report(path, args.pan)
