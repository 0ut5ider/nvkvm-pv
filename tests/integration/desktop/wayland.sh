#!/bin/bash
# ABOUTME: Verify an NVIDIA Wayland desktop and changing client pixels without a physical output.
# ABOUTME: Keep captures in a private directory and stop only the compositor started here.
set -euo pipefail
umask 077
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d /var/tmp/desktop.XXXXXXXX)
cd "$XDG_RUNTIME_DIR"
echo "$PWD"
export WAYLAND_DISPLAY=phase-c
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
platform=/usr/share/egl/egl_external_platform.d
export __EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES=$platform/10_nvidia_wayland.json:$platform/15_nvidia_gbm.json
weston --no-config --backend=headless --renderer=gl --width="${W:-1920}" --height="${H:-1080}" --socket="$WAYLAND_DISPLAY" --idle-time=0 --debug --log="$PWD/weston.log" >stdout 2>&1 &
p=$!
trap 'kill "$p" 2>/dev/null || true; wait "$p" || true' EXIT
sleep 3
grep 'GL renderer: NVIDIA' weston.log
capture() {
    mkdir "$1"
    (cd "$1" && timeout -k 2 8 weston-screenshooter)
    ffmpeg -nostdin -v error -i "$1"/wayland-screenshot-*.png -vf 'crop=iw:ih-80:0:80,format=rgb24' -f rawvideo "$1.rgb"
}
capture empty
timeout -k 3 30 glmark2-es2-wayland -b build:duration=12.0 >client.log 2>&1 &
client=$!
sleep 3
capture first
sleep 1
capture second
wait "$client" || { cat client.log; exit 1; }
grep -E 'GL_RENDERER: +NVIDIA' client.log
grep 'FPS:' client.log
python3 - "${W:-1920}" "${H:-1080}" <<'PY'
import sys
from pathlib import Path
a,b,c=[Path(f"{s}.rgb").read_bytes() for s in ("empty","first","second")]
width, height = map(int, sys.argv[1:])
if not len(a) == len(b) == len(c) == width * (height - 80) * 3:
    raise SystemExit("incomplete captures")
for desc,x,y in [("client",a,b),("animation",b,c)]:
    n=sum(x[i:i+3]!=y[i:i+3] for i in range(0,len(x),3))
    print(desc,n,"changed pixels")
    if n < 1000: raise SystemExit("no visible rendering")
PY
echo PASS
