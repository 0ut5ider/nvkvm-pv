# ABOUTME: Time Escape to both the pause banner and menu on the FreeRDP client.
# ABOUTME: Use fixed patches calibrated for Warzone 4.5.5 CAM_1A at 1920 by 1080.
import statistics

def brightness(frame, x, y):
    return sum(sum(frame[row * 480 + x:row * 480 + x + 10])
               for row in range(y, y + 8)) / 80

def state(frame):
    menu = brightness(frame, 223, 130)
    banner = brightness(frame, 322, 16)
    if menu < 63 and banner < 46:
        return "paused"
    if menu > 70 and banner > 51:
        return "playing"
    return "transition"

keys = []
frames = []
with open("menu.raw", "rb") as stream, open("events.tsv") as log:
    for line in log:
        kind, seconds, stamp, *extra = line.split()
        if kind == "key":
            keys.append((float(seconds), int(extra[0])))
        else:
            data = stream.read(480 * 270)
            if len(data) != 480 * 270:
                raise SystemExit("incomplete trace")
            frames.append((float(seconds), state(data)))
    if stream.read(1):
        raise SystemExit("extra frames")
if [n for _, n in keys] != [7, 9, 11, 13, 19, 21, 23, 25, 27, 29, 36, 38, 40, 42]:
    raise SystemExit("incomplete input schedule")

groups = {"before": [], "loaded": [], "after": []}
for t, n in keys:
    prior = [s for a, s in frames if t - .3 < a < t]
    if not prior or len(set(prior)) != 1 or prior[0] == "transition":
        raise SystemExit(f"unstable baseline at {n}")
    target = "paused" if prior[0] == "playing" else "playing"
    responses = [(a, s) for a, s in frames if t < a < t + 1.8]
    if not responses or responses[-1][0] < t + 1.6:
        raise SystemExit(f"missing response samples at {n}")
    delay = next((round((a - t) * 1000, 1) for i, (a, s) in enumerate(responses[:-2])
                  if s == target and all(v == target for _, v in responses[i:i+3])), None)
    print(n, target, delay)
    if n == 7:
        continue  # First Escape can dismiss startup UI. Report it separately.
    if delay is None or responses[-1][1] != target:
        raise SystemExit(f"no stable toggle at {n}")
    groups["before" if n < 15 else "loaded" if n < 34 else "after"].append(delay)
for group, values in groups.items():
    print(group, "n", len(values), "median ms", statistics.median(values), "max ms", max(values))
