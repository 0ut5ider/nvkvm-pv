#!/bin/bash
# ABOUTME: Measure Wayland buffer submissions around a GNOME screen capture.
# ABOUTME: Compare Vulkan mailbox (1) and FIFO (2) without an encoder or network.
set -euo pipefail
[[ $EUID != 0 && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]] || exit 2
[[ $# == 1 || ( $# == 2 && $2 == --animate ) ||
   ( $# == 2 && $2 == --exit-test && $1 == 2 && -z ${TEST_FIFO:-} ) ]] || exit 2
case ${1:-} in 1|2) mode=$1;; *) exit 2;; esac
source_dir=$(cd "$(dirname "$0")" && pwd)
if [[ -n ${TEST_MUTTER_DIR:-} ]]; then
    [[ -z ${TEST_FIFO:-} && $mode == 2 && $TEST_MUTTER_DIR == /* ]] || exit 2
    library=$(realpath -e "$TEST_MUTTER_DIR/libmutter-16.so.0")
fi
case ${TEST_FIFO:-} in
    on|off|no-timing) [[ $mode == 2 ]] || exit 2;;
    '') ;;
    *) exit 2;;
esac
umask 077
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d /var/tmp/gnome-check.XXXXXX)
cd "$XDG_RUNTIME_DIR"; echo "$PWD"
export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME WAYLAND_DISPLAY=c-gnome
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
export __EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES=/usr/share/egl/egl_external_platform.d/09_nvidia_wayland2.json:/usr/share/egl/egl_external_platform.d/15_nvidia_gbm.json

unset cube anim p wp
pipewire >pw.log 2>&1 &
pw=$!
cleanup() {
    for pid in "${cube:-}" "${anim:-}" "${p:-}" "${wp:-}" "$pw"; do
        if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || true; fi
    done
    tail -3 shell.log 2>/dev/null || true
}
trap cleanup EXIT
for n in {1..50}; do test -S pipewire-0 && break; sleep .1; done
test -S pipewire-0
wireplumber >wire.log 2>&1 &
wp=$!
shell=(gnome-shell)
if [[ -n ${TEST_MUTTER_DIR:-} ]]; then
    shell=(env LD_LIBRARY_PATH="$TEST_MUTTER_DIR" gnome-shell)
elif [[ -n ${TEST_FIFO:-} ]]; then
    gcc -Wall -Wextra -Werror -fPIC -shared "$source_dir/fifo_test.c" -o fifo.so -ldl -lwayland-server
    shell=(env LD_PRELOAD="$PWD/fifo.so" TEST_FIFO="$TEST_FIFO" gnome-shell)
fi
"${shell[@]}" --no-x11 --sm-disable --wayland --headless --wayland-display="$WAYLAND_DISPLAY" --virtual-monitor=1280x720@60 >shell.log 2>&1 &
p=$!

sleep 7
kill -0 "$p" "$pw" "$wp"
ls -l "$WAYLAND_DISPLAY"
grep -E 'Created gbm renderer for .*renderD' shell.log
grep -q libEGL_nvidia "/proc/$p/maps"
if [[ -n ${TEST_MUTTER_DIR:-} ]]; then
    awk -v path="$library" 'substr($0, length($0)-length(path)) == " " path { print; found=1; exit } END { exit !found }' "/proc/$p/maps"
    sha256sum "$library"
fi

python3 - <<'ESC'
import dbus
bus=dbus.SessionBus()
name='org.gnome.Mutter.RemoteDesktop'
controller=dbus.Interface(bus.get_object(name,'/org/gnome/Mutter/RemoteDesktop'),name)
session=dbus.Interface(bus.get_object(name,controller.CreateSession()),name+'.Session')
session.Start()
try:
    session.NotifyKeyboardKeysym(0xff1b,True)
    session.NotifyKeyboardKeysym(0xff1b,False)
finally:
    session.Stop()
ESC
sleep 1
if [[ ${2:-} == --exit-test ]]; then
    count_damage_assertions() {
        grep -c 'meta_wayland_buffer_process_damage: assertion' shell.log || test $? = 1
    }
    i=0
    for kind in clean term term clean clean term term clean clean term term clean; do
        i=$((i+1))
        before=$(count_damage_assertions)
        args=()
        if [[ $kind == clean ]]; then args=(--c 90); fi
        log=cube$i.log
        WAYLAND_DEBUG=client timeout -k 2 9 vkcube --present_mode 2 --wsi wayland --width 800 --height 500 --suppress_popups "${args[@]}" >"$log" 2>&1 &
        cube=$!
        sleep 1
        kill -0 "$cube"
        live=$(count_damage_assertions)
        if [[ $kind == term ]]; then
            sleep .7
            live=$(count_damage_assertions)
            kill "$cube"
        fi
        rc=0
        wait "$cube" || rc=$?
        unset cube
        sleep .5
        kill -0 "$p"
        after=$(count_damage_assertions)
        grep -q 'Selected GPU.*NVIDIA' "$log"
        n=$(grep -c 'wl_surface.*attach(wl_buffer' "$log")
        printf 'trial %d %s rc %d buffers %d live %d end %d\n' "$i" "$kind" "$rc" "$n" "$((live-before))" "$((after-live))"
        (( n >= 30 ))
        grep -q 'wp_fifo.*set_barrier' "$log"
        grep -q 'wp_commit_timer.*set_timestamp' "$log"
        if [[ $kind == clean ]]; then (( rc == 0 && n >= 90 )); else (( rc == 143 )); fi
    done
    total=$(count_damage_assertions)
    echo "total $total"
    (( total == 0 ))
    exit 0
fi
cat >capture.py <<'CODE'
import dbus, gi, sys
from dbus.mainloop.glib import DBusGMainLoop
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst
DBusGMainLoop(set_as_default=True)
Gst.init(None)
bus = dbus.SessionBus()
name = 'org.gnome.Mutter.ScreenCast'
def proxy(path):
    return bus.get_object(name, path)
root = dbus.Interface(proxy('/org/gnome/Mutter/ScreenCast'), name)
session = dbus.Interface(proxy(root.CreateSession({})), name + '.Session')
stream = dbus.Interface(proxy(session.RecordMonitor("", {})), name + '.Stream')
loop = GLib.MainLoop()
nodes = []
def start(node):
    nodes.append(int(node))
    loop.quit()
stream.connect_to_signal("PipeWireStreamAdded", start)
session.Start()
GLib.timeout_add_seconds(8, loop.quit)
loop.run()
if not nodes:
    raise SystemExit("no PipeWire node")
pipeline = Gst.parse_launch(
    f"pipewiresrc path={nodes[0]} ! "
    "videoconvert ! video/x-raw,format=NV12,width=1280,height=720 ! fdsink fd=1 sync=false"
)
try:
    pipeline.set_state(Gst.State.PLAYING)
    message = pipeline.get_bus().timed_pop_filtered(10 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
    if not message:
        print("window ended", file=sys.stderr)
    elif message.type == Gst.MessageType.ERROR:
        raise SystemExit(str(message.parse_error()))
finally:
    pipeline.set_state(Gst.State.NULL)
    session.Stop()

CODE
if [[ ${2:-} == --animate ]]; then
    timeout -k 2 36 stdbuf -oL weston-presentation-shm -f >feedback 2>&1 &
    anim=$!
    sleep 1
    kill -0 "$anim"
fi
WAYLAND_DEBUG=client timeout -k 2 45 vkcube --present_mode "$mode" --wsi wayland --width 800 --height 500 --suppress_popups >cube.log 2>&1 &
cube=$!
sleep 2
kill -0 "$cube"
grep -m1 'Selected GPU' cube.log
sample() {
    kill -0 "$cube"
    printf '%s %s ' "$1" "$(date +%s.%N)"
    grep -c 'wl_surface.*attach(wl_buffer' cube.log || test $? = 1
}
sample start
for i in {1..6}; do sleep 1; sample before; done
measure() {
    if [[ -z ${TEST_FIFO:-} && -z ${TEST_MUTTER_DIR:-} ]]; then
        wc -c >bytes
        return
    fi
    ffmpeg -xerror -v error -nostdin -f rawvideo -s 1280x720 -pix_fmt nv12 -i - \
        -vf crop=800:480 -f framemd5 frames
    count=$(grep -c '^0,' frames)
    echo "$((count * 1280 * 720 * 3 / 2))" >bytes
    echo "frames $count distinct $(grep '^0,' frames | cut -d, -f6 | sort -u | wc -l)"
}
timeout -k 2 22 python3 capture.py | measure &
capture=$!
while kill -0 "$capture" 2>/dev/null; do sleep 1; sample during; done
wait "$capture"
bytes=$(cat bytes)
echo "bytes $bytes"
(( bytes > 0 && bytes % (1280*720*3/2) == 0 )) || exit 1
for i in {1..6}; do sleep 1; sample after; done
if [[ -n ${anim:-} ]]; then
    kill -0 "$anim"
    wc -l feedback
    kill "$anim"
    unset anim
fi
if [[ -n ${TEST_FIFO:-} || -n ${TEST_MUTTER_DIR:-} ]]; then
    if [[ -n ${TEST_FIFO:-} ]]; then
        grep -Fx "TEST_FIFO=$TEST_FIFO" shell.log
    fi
    advertised=$(grep -c 'global(.*"wp_fifo_manager_v1"' cube.log || test $? = 1)
    barriers=$(grep -c 'wp_fifo.*set_barrier' cube.log || test $? = 1)
    echo "advertised $advertised barriers $barriers"
    timing=$(grep -c 'global(.*"wp_commit_timing_manager_v1"' cube.log || test $? = 1)
    targets=$(grep -c 'wp_commit_timer_v1.*set_timestamp' cube.log || test $? = 1)
    echo "timing $timing targets $targets"
    case ${TEST_FIFO:-on} in
        on) (( advertised > 0 && barriers > 0 && timing > 0 && targets > 0 ));;
        no-timing) (( advertised > 0 && barriers > 0 && timing == 0 && targets == 0 ));;
        off) (( advertised == 0 && barriers == 0 && targets == 0 ));;
    esac
fi
kill "$cube"
wait "$cube" || true
unset cube
grep -m2 'CRITICAL' shell.log || true
