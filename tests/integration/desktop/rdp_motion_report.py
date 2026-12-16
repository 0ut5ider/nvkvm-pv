# ABOUTME: Summarize observed changes on the FreeRDP client with two pauses as controls.
# ABOUTME: Times are client wall seconds relative to the launch request, before guest startup.
import statistics
import sys

origin = float(sys.argv[1])
samples = []
with open(sys.argv[2]) as stream:
    for line in stream:
        timestamp, count = line.split()
        samples.append((float(timestamp) - origin, int(count)))

for label, start, end in [
    ("alone", 3, 11), ("paused", 14, 16), ("loaded", 20, 28),
    ("paused", 31, 33), ("recovery", 37, 45),
]:
    region = [(t, n) for t, n in samples if start <= t < end]
    stamps = [t for t, _ in region]
    changes = [t for t, n in region if n >= 100]
    if not stamps or stamps[0] > start + .25 or stamps[-1] < end - .25:
        raise SystemExit(f"Missing samples for {label}")
    gaps = [1000 * (b - a) for a, b in zip(stamps, stamps[1:])]
    print(label, "samples", len(stamps), "changes", len(changes),
          "changes/s", len(changes) / (end - start),
          "max sample gap ms", round(max(gaps), 2))
    if label == "paused":
        if changes:
            raise SystemExit("Unexpected motion while paused")
    else:
        if len(changes) < 3:
            raise SystemExit("Missing animation")
        waits = [1000 * (b - a) for a, b in zip(changes, changes[1:])]
        print("change gaps ms p95", round(statistics.quantiles(waits, n=100)[94], 2),
              "max", round(max(waits), 2))
