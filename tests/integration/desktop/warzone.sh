#!/bin/bash
# ABOUTME: Exercise a Warzone 2100 campaign on a private NVIDIA Wayland session.
# ABOUTME: Count client Wayland commits, which do not measure displayed frames.
set -euo pipefail
[[ $EUID != 0 ]] || exit 2
backend=${WZ_BACKEND:-opengles}
[[ $backend == opengles || $backend == vulkan ]] || exit 2
root=$PWD
test -x "$root/usr/games/warzone2100.real"
umask 077
if [[ $# == 1 && $1 == --rdp ]]; then
    [[ $WAYLAND_DISPLAY == rdp-test && -S $XDG_RUNTIME_DIR/$WAYLAND_DISPLAY ]]
    cd "$XDG_RUNTIME_DIR"
    backend=vulkan
    duration=50
    display=(--fullscreen --resolution=1920x1080)
else
    [[ $# == 0 && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]] || exit 2
    duration=30
    display=(--window --resolution=1280x720)
    export XDG_RUNTIME_DIR
    XDG_RUNTIME_DIR=$(mktemp -d /var/tmp/gnome-check.XXXXXX)
    cd "$XDG_RUNTIME_DIR"; echo "$PWD"
    export XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME WAYLAND_DISPLAY=c-gnome
    export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
    export __EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES=/usr/share/egl/egl_external_platform.d/09_nvidia_wayland2.json:/usr/share/egl/egl_external_platform.d/15_nvidia_gbm.json

    gnome-shell --no-x11 --sm-disable --wayland --headless --wayland-display="$WAYLAND_DISPLAY" --virtual-monitor=1920x1080@60 >shell.log 2>&1 &
    p=$!
    trap 'kill "$p" 2>/dev/null || true; wait "$p" || true' EXIT
    sleep 7
    kill -0 "$p"
    ls -l "$WAYLAND_DISPLAY"
    grep -E 'Created gbm renderer for .*renderD' shell.log
    grep -q libEGL_nvidia "/proc/$p/maps"
fi

mkdir -p home/config
date +%s.%N
dev=()
for d in /dev/nvidia*; do dev+=(--dev-bind "$d" "$d"); done
export SDL_VIDEODRIVER=wayland VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json
rc=0
export WAYLAND_DEBUG=client
bwrap --unshare-pid --unshare-net --ro-bind /usr /usr --ro-bind /etc /etc --ro-bind /sys /sys \
 --symlink usr/bin /bin --symlink usr/lib64 /lib64 --symlink usr/lib /lib --dev /dev --proc /proc \
 --dev-bind /dev/dri /dev/dri "${dev[@]}" --ro-bind "$root" /opt/game --tmpfs /tmp \
 --bind "$PWD/home" /home/game --setenv HOME /home/game --chdir /home/game \
 --bind "$PWD/$WAYLAND_DISPLAY" /tmp/$WAYLAND_DISPLAY --setenv XDG_RUNTIME_DIR /tmp \
 --setenv LD_LIBRARY_PATH /opt/game/usr/lib/x86_64-linux-gnu \
 timeout -k 4 "$duration" /opt/game/usr/games/warzone2100.real --datadir=/opt/game/usr/share/games/warzone2100 --configdir=/home/game/config \
 --gfxbackend="$backend" "${display[@]}" --nosound --game=CAM_1A --debug=3d --debug=main --debug=video --debug=wz --flush-debug-stderr >game.log 2>&1 || rc=$?
date +%s.%N
if [[ $rc != 124 ]]; then
    grep -E 'Excluding deviceID|^(fatal|error) +\|' game.log >&2 || tail -25 game.log >&2
    exit 1
fi
if [[ $backend == vulkan ]]; then
    grep -F 'Picking device: NVIDIA' game.log
    grep -F 'Using VMA allocator vulkanApiVersion:' game.log
else
    grep -F 'OpenGL Renderer: NVIDIA' game.log
    grep -F 'OpenGL Version: OpenGL ES' game.log
fi
grep -F 'Loading scenario file wrf/cam1/cam1a.gam' game.log
grep -F 'shutting down graphics subsystem' game.log
if grep -E '^(fatal|error) +\|' game.log; then exit 1; fi
python3 - <<'PY'
import re
import statistics

# Vulkan can commit surface state twice for one buffer. Count only
# commits with a new, non-null buffer attached since the last commit.
pattern = re.compile(r'^\[\s*([\d.]+)\].*? -> wl_surface#(\d+)\.(attach|commit)\((.*)\)')
pending = set()
events = []
windows = set()
with open("game.log") as log:
    for line in log:
        # A remote pointer also attaches buffers to cursor surfaces.
        window = re.search(r'\.get_xdg_surface\(new id xdg_surface#\d+, wl_surface#(\d+)\)', line)
        if window:
            windows.add(window.group(1))
        match = pattern.match(line)
        if not match:
            continue
        timestamp, surface, action, args = match.groups()
        if action == "attach" and args.startswith("wl_buffer#"):
            pending.add(surface)
        else:
            if action == "commit" and surface in pending:
                events.append((timestamp, surface))
            pending.discard(surface)
events = [(t, surface) for t, surface in events if surface in windows]
if len({surface for _, surface in events}) != 1:
    raise SystemExit("expected one buffered game surface")
times = [float(t) for t, _ in events]
# Exclude startup and teardown. Use a fixed 20 seconds after warmup.
if times[-1] - times[0] < 25000:
    raise SystemExit("insufficient commit span")
window = [t for t in times if 5000 <= t - times[0] < 25000]
gaps = [b - a for a, b in zip(window, window[1:])]
print("commits", len(window), "per_second", len(window) / 20,
      "p95_ms", round(statistics.quantiles(gaps, n=100)[94], 2),
      "max_ms", round(max(gaps), 2))
PY
