#!/bin/bash
# ABOUTME: Run FreeCAD under XWayland in a private GNOME session.
# ABOUTME: Check NVIDIA GLX, geometry, resizing and two views of the plate.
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
trap 'kill "$p" 2>/dev/null || true; tail -22 shell.log' EXIT
sleep 7
kill -0 "$p"
ls -l "$WAYLAND_DISPLAY"
grep -E 'Created gbm renderer for .*renderD' shell.log
grep -q libEGL_nvidia "/proc/$p/maps"
export QT_QPA_PLATFORM=xcb DISPLAY XAUTHORITY
DISPLAY=$(sed -nE 's/.*Using public X11 display (:[0-9]+),.*/\1/p' shell.log)
auth=(.mutter-Xwaylandauth.*)
[[ -n $DISPLAY && ${#auth[@]} == 1 && -f ${auth[0]} ]]
XAUTHORITY=$PWD/${auth[0]}
timeout 12 glxinfo -B | grep 'OpenGL renderer string: NVIDIA'
cat >scene.FCMacro <<'PY'
import FreeCAD as App, FreeCADGui as Gui, Part, os, traceback
from PySide import QtCore
path=os.environ["XDG_RUNTIME_DIR"]
def run():
    try:
        doc = App.newDocument()
        part = doc.addObject("Part::Feature","Plate")
        part.Shape = Part.makeBox(50,40,10).cut(Part.makeCylinder(9,12,App.Vector(25,20,-1)))
        doc.recompute()
        view=Gui.activeDocument().activeView()
        view.viewAxonometric()
        view.fitAll()
        Gui.updateGui()
        view.saveImage(path+"/plate.png",800,600,"Current")
        Gui.getMainWindow().resize(1100,720)
        view.viewTop()
        view.fitAll()
        Gui.updateGui()
        view.saveImage(path+"/top.png",800,600,"Current")
        with open(path+"/cad.result","w") as f:
            f.write(str(part.Shape.Volume)+"\n")
            f.writelines(sorted(set(i.split()[-1]+"\n" for i in open("/proc/self/maps") if "nvidia" in i or "swrast" in i)))
        App.closeDocument(doc.Name)
    except:
        open(path+"/cad.error","w").write(traceback.format_exc())
    QtCore.QTimer.singleShot(500,Gui.getMainWindow().close)
QtCore.QTimer.singleShot(2000,run)
PY
rc=0
timeout -k 3 35 freecad "$PWD/scene.FCMacro" >cad.log 2>&1 || rc=$?
tail -c 900 cad.log
echo rc=$rc
if [[ -e cad.error ]]; then cat cad.error; exit 1; fi
[[ $rc == 0 ]]
grep 'libGLX_nvidia' cad.result
if grep -q swrast cad.result; then exit 1; fi
python3 - <<'PY'
from pathlib import Path
import math
volume = float(Path("cad.result").read_text().splitlines()[0])
if not math.isclose(volume, 10 * (50 * 40 - math.pi * 9**2)):
    raise SystemExit("unexpected volume")
PY
for view in plate top; do
    ffmpeg -v error -nostdin -i "$view.png" -f rawvideo -pix_fmt rgb24 "$view.rgb"
    [[ $(stat -c %s "$view.rgb") == 1440000 ]]
done
if cmp -s plate.rgb top.rgb; then exit 1; fi
sha256sum plate.png top.png
echo PASS
