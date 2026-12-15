#!/bin/bash
# ABOUTME: Record a reference media source through OBS and NVIDIA NVENC.
# ABOUTME: Use a private copy of the default profile and verify decoded frames.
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
export QT_QPA_PLATFORM=wayland XDG_CONFIG_HOME="$PWD/config"
d="$XDG_CONFIG_HOME/obs-studio"
mkdir -p "$d/basic/profiles/Untitled" "$d/basic/scenes"
sed 's/FirstRun=true/FirstRun=false/' "$HOME/.config/obs-studio/global.ini" >"$d/global.ini"
cat >"$d/basic/profiles/Untitled/basic.ini" <<EOF
[General]
Name=Untitled
[Video]
BaseCX=1920
BaseCY=1080
OutputCX=1280
OutputCY=720
FPSCommon=30
[Output]
Mode=Simple
[SimpleOutput]
FilePath=$PWD
RecFormat2=mkv
RecQuality=Small
RecEncoder=nvenc
StreamEncoder=nvenc
EOF
python3 - <<'PY'
from pathlib import Path
import json,uuid
scene=Path('obs-studio/basic/scenes/Untitled.json')
data=json.loads((Path.home()/'.config'/scene).read_text())
src=dict(name='Clip',uuid=str(uuid.uuid4()),id='ffmpeg_source',versioned_id='ffmpeg_source',settings=dict(local_file='/opt/kf-perf-bench/assets/clip-1080p60-hevc.mkv',is_local_file=True,looping=True,hw_decode=True))
data['sources'][0]['settings'].update(id_counter=1,items=[dict(name=src['name'],source_uuid=src['uuid'],visible=True,id=1)])
data['sources'].append(src)
data['modules']['output-timer'].update(recordTimerSeconds=10,autoStartRecordTimer=True)
(Path('config')/scene).write_text(json.dumps(data))
PY
timeout -s INT -k 6 39 obs --multi --verbose --startrecording --disable-updater >obs.log 2>&1 &
job=$!
rc=0
wait "$job" || rc=$?
# The recording timer ends the file. The outer timeout closes the UI.
[[ $rc == 0 || $rc == 124 ]]
grep 'OpenGL loaded successfully.*NVIDIA' obs.log
grep "obs-nvenc: 'simple_video_recording'.*settings:" obs.log
if grep -Ei 'error: .*nvenc|init_specific_encoder failed|obs-x264: .simple_video_recording' obs.log; then
    echo "Encoder initialization failed or retried" >&2
    exit 1
fi
grep '==== Recording Stop' obs.log
grep -Ei 'OpenGL loaded|NVENC|Clip|writing file|Recording|dropped|skipped|lagged|failed|error' obs.log|tail -30
ls -lh *.mkv
ffprobe -v error -select_streams v:0 -count_packets -show_entries stream=codec_name,width,height,nb_read_packets -of csv=p=0 ./*.mkv | grep "^h264,1280,720,"
ffmpeg -v error -nostdin -xerror -i ./*.mkv -map 0:v -f framemd5 frames
count=$(grep -c '^0,' frames)
unique=$(grep '^0,' frames | cut -d, -f6 | sort -u | wc -l)
echo "decoded=$count unique=$unique"
(( count >= 240 && unique >= 200 ))
echo PASS
