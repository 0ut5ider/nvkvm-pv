#!/bin/bash
# ABOUTME: Exercise loopback FreeRDP in a private GNOME session.
# ABOUTME: Check input before and after reconnecting to the same application.
set -euo pipefail
[[ $EUID != 0 && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]] || exit 2
umask 077
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d /var/tmp/gnome-check.XXXXXX)
cd "$XDG_RUNTIME_DIR"; echo "$PWD"
export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME WAYLAND_DISPLAY=c-gnome
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
export __EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES=/usr/share/egl/egl_external_platform.d/09_nvidia_wayland2.json:/usr/share/egl/egl_external_platform.d/15_nvidia_gbm.json

gnome-shell --sm-disable --wayland --headless --wayland-display="$WAYLAND_DISPLAY" --virtual-monitor=1920x1080@60 >shell.log 2>&1 &
p=$!
clients=("$p")
cleanup() {
    if [[ -n ${rdp:-} ]]; then kill "$rdp" 2>/dev/null || true; fi
    kill "${clients[@]}" 2>/dev/null || true
    wait || true
}
trap cleanup EXIT
sleep 7
kill -0 "$p"
ls -l "$WAYLAND_DISPLAY"
grep -E 'Created gbm renderer for .*renderD' shell.log
grep -q libEGL_nvidia "/proc/$p/maps"
export DISPLAY XAUTHORITY
DISPLAY=$(sed -nE 's/.*Using public X11 display (:[0-9]+),.*/\1/p' shell.log)
auth=(.mutter-Xwaylandauth.*)
[[ -n $DISPLAY && ${#auth[@]} == 1 && -f ${auth[0]} ]]
XAUTHORITY=$PWD/${auth[0]}
timeout 12 glxinfo -B | grep 'OpenGL renderer string: NVIDIA'
[[ -z $(ss -H -ltn 'sport = :3393') ]] || exit 2
openssl req -newkey rsa:2048 -nodes -x509 -days 1 -subj /CN=localhost -addext subjectAltName=IP:127.0.0.1 -keyout key.pem -out cert.pem 2>/dev/null
HOME="$PWD" weston --no-config --backend=rdp --renderer=gl --address=127.0.0.1 --port=3393 --width=1280 --height=720 --rdp-tls-key="$PWD/key.pem" --rdp-tls-cert="$PWD/cert.pem" --socket=rdp-test --idle-time=0 --log="$PWD/weston.log" >stdout 2>&1 &
server=$!
clients+=("$server")
sleep 3
kill -0 "$server"
grep 'GL renderer:.*NVIDIA' weston.log
[[ $(ss -H -ltn 'sport = :3393' | awk '{print $4}') == 127.0.0.1:3393 ]]
FINGER=$(openssl x509 -in cert.pem -noout -fingerprint -sha256 |cut -d= -f2|tr -d : |tr A-F a-f)
for attempt in 1 2; do
    echo "connection $attempt"
    xfreerdp3 /v:127.0.0.1:3393 /cert:fingerprint:sha256:"$FINGER" /sec:tls /size:1280x720 /u:"$(id -un)" /p: +clipboard /log-level:INFO >"client-$attempt.log" 2>&1 &
    rdp=$!
    sleep 3
    if [[ $attempt == 1 ]]; then
        start=0
        WAYLAND_DISPLAY=rdp-test stdbuf -oL weston-eventdemo --width=1200 --height=650 >events.log 2>&1 &
        app=$!
        clients+=("$app")
    else
        start=$(wc -l <events.log)
    fi
    kill -0 "$app"
    sleep 3
    if ! kill -0 "$rdp"; then tail -18 "client-$attempt.log"; exit 1;fi
    xwininfo -root -tree |grep -i freerdp
    python3 - <<'PY'
import ctypes as c
import time
import dbus

bus=dbus.SessionBus()
name='org.gnome.Mutter.RemoteDesktop'
controller=dbus.Interface(bus.get_object(name,'/org/gnome/Mutter/RemoteDesktop'),name)
path=controller.CreateSession()
s=dbus.Interface(bus.get_object(name,path),name+'.Session')
s.Start()
def tap(n):
    s.NotifyKeyboardKeysym(n,True)
    s.NotifyKeyboardKeysym(n,False)
    time.sleep(.05)
try:
    tap(0xff1b)
    time.sleep(1)
    x = c.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = c.c_void_p
    d = c.c_void_p(x.XOpenDisplay(None))
    if not d:
        raise SystemExit("Cannot open XWayland")
    xt = c.CDLL("libXtst.so.6")
    # The private GNOME monitor is 1920 by 1080. Target its center.
    for a,b in [(960,540),(980,560),(960,540)]:
        xt.XTestFakeMotionEvent(d, -1, a, b, 0)
        x.XSync(d,0)
        time.sleep(.25)
    for state in (1,0):
        xt.XTestFakeButtonEvent(d, 1, state, 0)
        x.XSync(d,0)
        time.sleep(.1)
    x.XCloseDisplay(d)
    # A new remote seat needs a click to focus the existing window.
    for char in "kayfabe":
        tap(ord(char))
    time.sleep(1)
finally:
    s.Stop()
PY
    timeout 6 gnome-screenshot -f "$PWD/input-$attempt.png"
    tail -n "+$((start+1))" events.log | tee "input-$attempt.log"
    python3 - "input-$attempt.log" <<'PY'
from pathlib import Path
import re
import sys

log = Path(sys.argv[1]).read_text()
keys = re.findall(r"unicode: (\d+), state: (pressed|released)", log)
actual = [(chr(int(k)), state) for k, state in keys if 32 <= int(k) < 127]
expected = [(k, state) for k in "kayfabe" for state in ("pressed", "released")]
if actual != expected:
    raise SystemExit(f"Unexpected key sequence {actual}")
motion = re.findall(r"^motion .*x: ([\d.]+), y: ([\d.]+)", log, re.M)
if len(set(motion)) < 2:
    raise SystemExit("Missing pointer movement")
if re.findall(r"button: 272, state: (\w+)", log) != ["pressed", "released"]:
    raise SystemExit("Missing left click")
PY
    kill "$rdp"
    wait "$rdp" || true
    rdp=
    sleep 2
    kill -0 "$app"
done
cleanup
trap - EXIT
[[ -z $(ss -H -ltn 'sport = :3393') ]]
echo PASS
