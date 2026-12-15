#!/bin/bash
# ABOUTME: Render a factory scene with NVIDIA CUDA and check the actual tracing device.
# ABOUTME: Preserve the image and renderer log under a new temporary directory.
set -eu
cd "$(mktemp -d /var/tmp/cycles.XXXXXX)"
echo "$PWD"
cat >render.py <<'PY'
import bpy
prefs=bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type="CUDA"
prefs.refresh_devices()
for dev in prefs.devices:
    dev.use=dev.type=="CUDA"
    print(dev.name,dev.type,dev.use,flush=True)
if not any(dev.use for dev in prefs.devices): raise Exception("No CUDA GPU")
scene=bpy.context.scene
scene.render.engine='CYCLES'
scene.cycles.device='GPU'
scene.cycles.samples=12
scene.cycles.use_denoising=False
scene.render.resolution_x=640
scene.render.resolution_y=360
scene.render.resolution_percentage=100
scene.render.filepath=bpy.path.abspath("//cube.png")
bpy.ops.render.render(write_still=True)
PY
timeout -k 8 120 "${BLENDER:-blender}" -b --debug-cycles --factory-startup --python-exit-code 3 -P render.py >log 2>&1 || { tail -16 log;exit 1; }
grep -E 'Path tracing on: NVIDIA .*\(CUDA\)' log
test -s cube.png
ls -lh cube.png
