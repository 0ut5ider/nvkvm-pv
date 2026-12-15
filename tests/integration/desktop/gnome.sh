#!/bin/bash
# ABOUTME: Check a normal user's GNOME compositor and NVIDIA Wayland application.
# ABOUTME: Compare captures below the top panel to exclude clock updates.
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
timeout 7 gnome-screenshot -f "$PWD/idle.png"
timeout -k 2 25 glmark2-es2-wayland -b build:duration=12.0 >client 2>&1 &
client=$!
sleep 3
timeout 7 gnome-screenshot -f "$PWD/first.png"
sleep 1
timeout 7 gnome-screenshot -f "$PWD/second.png"
wait "$client"
grep -E 'GL_RENDERER: +NVIDIA' client
grep 'FPS:' client
sha256sum *.png
kill -0 "$p"
for capture in idle first second; do
    ffmpeg -v error -nostdin -i "$capture.png" -vf 'crop=iw:ih-80:0:80,format=rgb24' -f rawvideo "$capture.rgb"
done
python3 - <<'PY'
from pathlib import Path
idle, first, second = [Path(f"{name}.rgb").read_bytes() for name in ("idle", "first", "second")]
if not len(idle) == len(first) == len(second) == 1920 * 1000 * 3:
    raise SystemExit("missing pixels")
for desc, x, y in [("window", idle, first), ("animation", first, second)]:
    n = sum(x[i:i+3] != y[i:i+3] for i in range(0, len(x), 3))
    print(desc, n, "changed pixels")
    if n < 1000:
        raise SystemExit("no visible rendering")
PY
echo PASS
