#!/bin/bash
# ABOUTME: Measure GNOME presentation feedback with an NVIDIA GL client active.
# ABOUTME: The timing probe is a separate shared-memory surface on a virtual display.
set -euo pipefail
[[ $EUID != 0 && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]] || exit 2
umask 077
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d /var/tmp/gnome-check.XXXXXX)
cd "$XDG_RUNTIME_DIR"; echo "$PWD"
export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME WAYLAND_DISPLAY=c-gnome
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
export __EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES=/usr/share/egl/egl_external_platform.d/09_nvidia_wayland2.json:/usr/share/egl/egl_external_platform.d/15_nvidia_gbm.json

gnome-shell --no-x11 --sm-disable --wayland --headless --wayland-display="$WAYLAND_DISPLAY" --virtual-monitor=1920x1080@60 >shell.log 2>&1 &
p=$!
trap 'kill "$p" 2>/dev/null || true; tail -22 shell.log' EXIT
sleep 7
kill -0 "$p"
ls -l "$WAYLAND_DISPLAY"
grep -E 'Created gbm renderer for .*renderD' shell.log
grep -q libEGL_nvidia "/proc/$p/maps"
date +%s.%N
timeout -k 2 18 stdbuf -oL weston-presentation-shm -f >feedback 2>&1 &
client=$!
timeout -k 3 28 glmark2-es2-wayland --swap-mode fifo -b build:duration=15.0 >client.log 2>&1
date +%s.%N
wait "$client" || test $? = 124
grep -E 'GL_RENDERER: +NVIDIA' client.log
grep 'FPS:' client.log
python3 - <<'PY'
from pathlib import Path
import re, statistics, math
values = [int(v) for v in re.findall(r'p2p\s+(\d+) us',Path("feedback").read_text())]
if not values or values[0] != 0:
    raise SystemExit("missing initial presentation")
samples = []
elapsed = 0
for delta in values[1:]:
    start = elapsed
    elapsed += delta
    if start >= 1_000_000 and elapsed <= 14_000_000:
        samples.append(delta)
if elapsed < 15_000_000 or len(samples) < 100 or min(samples) <= 0:
    raise SystemExit("incomplete presentation trace")
ordered = sorted(samples)
p99 = ordered[math.ceil(.99 * len(samples))-1]
low = 1e6 / statistics.mean(ordered[-math.ceil(.01 * len(samples)):])
print("frames", len(samples), "fps", round(1e6/statistics.mean(samples),2),
      "slowest_percent_fps", round(low,2), "p99_us", p99, "max_us", max(samples))
print("intervals_us", *samples)
PY
