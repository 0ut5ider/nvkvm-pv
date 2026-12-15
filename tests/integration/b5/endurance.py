#!/usr/bin/env python3
# ABOUTME: Run three bounded GPU jobs concurrently and verify every result.
# ABOUTME: Check guest identity, kernel messages and active slab objects on each host.
import argparse
import concurrent.futures
import json
from pathlib import Path
import re
import shlex
import subprocess
import time

from results import require_work

FAULT = re.compile(r'BUG:|Oops:|WARNING: CPU|general protection fault|KASAN:|'
                   r'Kernel panic|soft lockup|rcu: .*stall|segfault at|'
                   r'Redzone|Freepointer corrupt|slab corruption|NVRM: Xid')
ENV = """set -eu
export LD_LIBRARY_PATH=/tmp/gl/usr/lib/x86_64-linux-gnu
export OCL_ICD_VENDORS=/tmp/gl/etc/OpenCL/vendors
export __EGL_VENDOR_LIBRARY_FILENAMES=/tmp/vendor.json XDG_RUNTIME_DIR=/tmp
"""
JOBS = {
    "graphics": """timeout -k 3 60 /tmp/egl-test 200 10000
timeout -k 3 60 /tmp/cltest""",
    "compute": "timeout -k 3 60 /var/tmp/kf-residency device 32 100",
    "prefetch": "timeout -k 3 60 /var/tmp/kf-residency both 16 100",
    "video": """timeout -k 3 60 ffmpeg -v error -f lavfi -i testsrc2=size=1280x720:rate=60 -frames:v 180 -c:v h264_nvenc -f null -
timeout -k 3 60 ffmpeg -v error -c:v hevc_cuvid -i /opt/kf-perf-bench/assets/clip-1080p60-hevc.mkv -frames:v 60 -f md5 -
timeout -k 3 60 /var/tmp/kf-residency both 16 4"""
}
SLAB = """awk 'NR>2 {print $1,$2,$4}' /proc/slabinfo"""
IDENTITY = """set -eu
hostname
cat /proc/sys/kernel/random/boot_id /sys/module/nvkvm_guest/srcversion
if grep -E '^nvidia(_| )' /proc/modules; then exit 1; fi
"""
HEALTH = """dmesg | grep -Ei 'BUG:|Oops:|WARNING: CPU|general protection fault|KASAN:|Kernel panic|soft lockup|rcu: .*stall|segfault at|Redzone|Freepointer corrupt|slab corruption|NVRM: Xid' || true
"""


def guest(node, script):
    directory, vmid = node
    result = subprocess.run(["python3", str(args.agent), vmid], cwd=directory,
                            input=script, text=True, capture_output=True, timeout=210)
    if result.returncode:
        raise RuntimeError(f"{vmid} rc={result.returncode}: {result.stdout} {result.stderr}")
    return result.stdout + result.stderr


def exercise(role):
    script = ENV + JOBS[role]
    if args.graphics_dir:
        script = "set -eu\n" + JOBS[role]
        if role == "graphics":
            script = f"""set -eu
cd -- {shlex.quote(args.graphics_dir)}
export LD_LIBRARY_PATH="$PWD/usr/lib/x86_64-linux-gnu"
export OCL_ICD_VENDORS="$PWD/etc/OpenCL/vendors"
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
export XDG_RUNTIME_DIR="$PWD"
timeout -k 3 60 ./egl-test 200 10000
timeout -k 3 60 ./cltest
timeout -k 3 60 ./pixels
"""
    output = guest(nodes[role], IDENTITY + script)
    if not output.startswith(identities[role]):
        raise RuntimeError(f"{role} boot or module changed")
    require_work(role, output, pixels=bool(args.graphics_dir))
    return output


def snapshot(tick):
    data = {"host": subprocess.check_output(["bash", "-ec", SLAB], text=True)}
    for role, node in nodes.items():
        report = guest(node, IDENTITY + HEALTH + SLAB)
        if not report.startswith(identities[role]) or FAULT.search(report):
            raise RuntimeError(f"{role} failed health check: {report[:600]}")
        data[role] = report[len(identities[role]):]
    for name, output in data.items():
        if len(output.splitlines()) < 10:
            raise RuntimeError(f"Missing slab data from {name}")
        (args.out / f"{tick:06d}.{name}.slab").write_text(output)
    log = subprocess.check_output(["journalctl", "-k", "--since", f"@{start_epoch}",
                                   "--no-pager", "-o", "cat"], text=True)
    for line in log.splitlines():
        if FAULT.search(line):
            raise RuntimeError(line)


def run():
    for role, node in nodes.items():
        identity = guest(node, IDENTITY)
        name, boot, version = identity.splitlines()
        if name != "gpu-trial-" + node[1] or len(boot) != 36 or version != args.version:
            raise RuntimeError(identity)
        identities[role] = identity
        print(role, name, boot, version, flush=True)
    snapshot(0)
    start = time.monotonic()
    checkpoint = 300
    count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        with (args.out / "results.jsonl").open("x", buffering=1) as log:
            while time.monotonic() - start < args.seconds:
                before = time.monotonic()
                futures = {k: pool.submit(exercise, k) for k in nodes}
                results = {k: f.result() for k, f in futures.items()}
                count += 1
                elapsed = int(time.monotonic() - start)
                log.write(json.dumps(dict(round=count, elapsed=elapsed, output=results)) + "\n")
                if elapsed >= checkpoint:
                    snapshot(elapsed)
                    print(f"elapsed={elapsed} rounds={count}", flush=True)
                    checkpoint = elapsed + 300
                time.sleep(max(0, min(start + args.seconds, before + 10) - time.monotonic()))
    elapsed = int(time.monotonic() - start)
    snapshot(elapsed)
    if count < args.seconds / 60:
        raise RuntimeError("Fewer than one verified round per minute")
    print(f"PASS seconds={elapsed} rounds={count}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--graphics-dir", help="Guest probe directory for the Phase C pixel test")
    parser.add_argument("--seconds", type=int, required=True, choices=(60, 7200, 43200))
    for role in ("graphics", "compute"):
        parser.add_argument("--" + role, nargs=2, required=True, metavar=("DIR", "VMID"))
    third = parser.add_mutually_exclusive_group(required=True)
    for role in ("prefetch", "video"):
        third.add_argument("--" + role, nargs=2, metavar=("DIR", "VMID"))
    args = parser.parse_args()
    args.agent = args.agent.resolve(strict=True)
    nodes = {k: getattr(args, k) for k in JOBS if getattr(args, k)}
    if len({v[1] for v in nodes.values()}) != 3:
        parser.error("Use three distinct guests")
    args.out.mkdir()
    identities = {}
    start_epoch = int(time.time())
    try:
        run()
    except BaseException:
        (args.out / "result.done").write_text("FAIL\n")
        raise
    (args.out / "result.done").write_text("PASS\n")
