#!/bin/bash
# ABOUTME: Check Chromium WebGL 2 readback on an NVIDIA XWayland desktop.
# ABOUTME: Require matching visible colors and reject GPU process restarts.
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
trap 'kill "$p" 2>/dev/null || true' EXIT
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
cat >check.html <<'HTML'
<body style="background:#123;color:white;font:24px sans-serif"><p id="text"></p><canvas width="640" height="320"></canvas>
<script>
const canvas=document.querySelector('canvas');
const gl=canvas.getContext('webgl2',{failIfMajorPerformanceCaveat:true});
if(!gl) console.log('TRIAL no WebGL2');
else {
 const e=gl.getExtension('WEBGL_debug_renderer_info');
 const renderer=e?gl.getParameter(e.UNMASKED_RENDERER_WEBGL):'unknown';
 console.log('TRIAL renderer '+renderer);
 document.querySelector('p').textContent=renderer;
 let frame=0;
 function paint(){
   gl.clearColor(frame%2,0.5,1-frame%2,1);
   gl.clear(gl.COLOR_BUFFER_BIT);
   const p=new Uint8Array(4);
   gl.readPixels(300,150,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p);
   if (gl.isContextLost()||gl.getError()!==0||p[0]!==255*(frame%2)||Math.abs(p[1]-128)>1||p[2]!==255*(1-frame%2)||p[3]!==255) throw Error('TRIAL invalid readback '+p);
   frame++;
   if (frame===30) console.log('TRIAL verified 30 '+renderer);
   if (frame<30) requestAnimationFrame(paint);
   else if(frame<32) setTimeout(()=>requestAnimationFrame(paint),3500);
   if (frame===31) console.log('TRIAL second color');
 }
 requestAnimationFrame(paint);
}
</script>
HTML
chromium --user-data-dir="$PWD/profile" --no-first-run --disable-background-networking \
  --ozone-platform=x11 --use-gl=angle --use-angle=vulkan --enable-features=Vulkan \
  --disable-vulkan-surface --disable-software-rasterizer \
  --disable-sync --enable-logging=stderr \
  --window-size=1280,860 --app="file://$PWD/check.html" >browser.log 2>&1 &
browser=$!
trap 'kill "$browser" "$p" 2>/dev/null || true' EXIT
capture(){
    for n in {1..100}; do
        if grep -Fq "$1" browser.log; then break; fi
        sleep .1
    done
    grep -F "$1" browser.log || { tail -12 browser.log; return 1; }
    sleep .4
    timeout 7 gnome-screenshot -f "$PWD/$2.png"
}
capture 'TRIAL verified 30 ANGLE (NVIDIA' first
capture 'TRIAL second color' second
kill -0 "$browser"
if grep -E 'GPU process exited|TRIAL invalid|TRIAL no WebGL2' browser.log; then exit 1; fi
python3 - "$browser" <<'PY'
from pathlib import Path
import subprocess
import sys

rows = subprocess.check_output(
    ['ps', '-C', 'chromium', '-o', 'pid=,ppid=,args='], text=True
).splitlines()
processes = [row.split(maxsplit=2) for row in rows]
gpu = []
pending = [sys.argv[1]]
while pending:
    parent = pending.pop()
    for pid, ppid, args in processes:
        if ppid == parent:
            pending.append(pid)
            if '--type=gpu-process' in args.split():
                gpu.append(pid)
if len(gpu) != 1:
    raise SystemExit(f'Expected one Chromium GPU process, found {gpu}')
status = Path('/proc', gpu[0], 'status').read_text().splitlines()
mode = next(line.split()[1] for line in status if line.startswith('Seccomp:'))
print('GPU process', gpu[0], 'Seccomp', mode)
for file,red,blue in [('first.png',255,0),('second.png',0,255)]:
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-i',file,'-pix_fmt','rgb24','-f','rawvideo','-'])
    n=sum(raw.count(bytes([red,g,blue])*64)*64 for g in (127,128))
    print(file,'matched pixels in solid runs',n)
    if n < 150000:
        raise SystemExit('expected a solid 640x320 WebGL surface')
if mode != '2':
    raise SystemExit('Chromium GPU process lacks seccomp filtering')
PY
echo PASS
