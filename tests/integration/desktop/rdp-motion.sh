#!/bin/bash
# ABOUTME: Start the private loopback desktop as an ordinary guest user.
# ABOUTME: Serve a 720p cube or a 1080p Warzone session for remote client checks.
set -euCo pipefail
[[ $EUID != 0 ]]
size=(--width=1280 --height=720)
if [[ $# == 2 && $1 == --warzone ]]; then
    size=(--width=1920 --height=1080)
    game=$(realpath "$2")
    script=$(realpath "$(dirname "$0")/warzone.sh")
    test -x "$game/usr/games/warzone2100.real"
    test -f "$script"
elif [[ $# != 0 ]]; then
    exit 2
fi
umask 077
export XDG_RUNTIME_DIR=$PWD
export WAYLAND_DISPLAY=rdp-test GDK_BACKEND=wayland
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
export __EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES=/usr/share/egl/egl_external_platform.d/09_nvidia_wayland2.json:/usr/share/egl/egl_external_platform.d/15_nvidia_gbm.json
[[ -z $(ss -H -ltn 'sport = :3393') ]] || exit 2
openssl req -newkey rsa:2048 -nodes -x509 -days 1 -subj /CN=localhost -addext subjectAltName=IP:127.0.0.1 -keyout key.pem -out cert.pem 2>/dev/null
HOME="$PWD" weston --no-config --backend=rdp --renderer=gl --address=127.0.0.1 --port=3393 "${size[@]}" --rdp-tls-key="$PWD/key.pem" --rdp-tls-cert="$PWD/cert.pem" --socket=rdp-test --idle-time=0 --log="$PWD/weston.log" >stdout 2>&1 &
server=$!

trap 'kill "$server" 2>/dev/null || true; wait "$server" || true' EXIT
sleep 2
grep 'GL renderer:.*NVIDIA' weston.log
[[ $(ss -H -ltn 'sport = :3393' | awk '{print $4}') == 127.0.0.1:3393 ]]
openssl x509 -in cert.pem -noout -fingerprint -sha256 |cut -d= -f2|tr -d : |tr A-F a-f >finger
for i in {1..110}; do
    [[ ! -e stop ]] || exit 0
    if [[ -e launch ]]; then break; fi
    sleep 1
done
test -e launch
if [[ $# == 2 ]]; then
    (cd "$game" && bash "$script" --rdp)
    exit
fi
export WAYLAND_DEBUG=client
stdbuf -oL vkcube --wsi wayland --width 900 --height 540 --suppress_popups >app.log 2>&1 &
app=$!
trap 'kill -CONT "$app" 2>/dev/null || true; kill "$app" "$server" 2>/dev/null || true; wait || true' EXIT
echo "start $(date +%s.%N)"
for i in 1 2; do
 sleep 12
 kill -STOP "$app"
 echo "paused $(date +%s.%N)"
 sleep 5
 kill -CONT "$app"
 echo "resumed $(date +%s.%N)"
done
sleep 12
kill -0 "$app"
echo "end $(date +%s.%N)"
grep 'Selected GPU.*NVIDIA' app.log
grep -c 'wl_surface.*attach(wl_buffer' app.log
sleep 2
