#!/usr/bin/python3
# ABOUTME: Exercise group power controls on the three private pve01 GPU guests.
# ABOUTME: Only change disk-independent arguments after the endurance run passes.
import argparse
from pathlib import Path
import subprocess
import sys

import pve_status

BASE = pve_status.BASE
PHASE = BASE / "phase-c"
PRIVATE = BASE / "runC10"
ROOT = Path("/proc/1008384/root")
NATIVE = Path("/OS-Drive/nvkvm-live-9038/native")
IDS = tuple(str(dest) for _, dest, _ in pve_status.GUESTS)
FILTER = ",".join(IDS)
SHARE = f" -virtfs local,path={BASE}/nvkvm-v0.2.5,mount_tag=nvkvm_src,security_model=none,readonly=on"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def finished(directory):
    for name, value in [("43200.done", "0"), ("43200/result.done", "PASS")]:
        path = directory / name
        require(path.is_file() and path.read_text().strip() == value,
                f"Endurance incomplete or failed at {path}")


def manager():
    require((PRIVATE / "manager.pid").read_text().strip() == "1008384"
            and (ROOT / "run/qemu-server").samefile(PRIVATE / "runtime")
            and not (ROOT / "etc/pve").samefile("/etc/pve")
            and (ROOT / "usr/bin/kvm").samefile(BASE / "pve-trial2/usr/bin/kvm"),
            "Unexpected manager or mounts")


def private(*command):
    manager()
    subprocess.run(["nsenter", "-t", "1008384", "-m", "-n", "-i", "--", *command], check=True)


def config(vmid, shared, onboot=False):
    original = (PHASE / "transition38" / f"{vmid}.attached").read_text()
    require(original.count(SHARE + "\n") == 1 and original.count("onboot: 0\n") == 1,
            f"Invalid saved configuration for {vmid}")
    if not shared:
        original = original.replace(SHARE + "\n", "\n")
    if onboot:
        original = original.replace("onboot: 0\n", "onboot: 1\n")
    return original


def current(vmid):
    return (ROOT / f"etc/pve/nodes/pve01/qemu-server/{vmid}.conf").read_text()


def check_config(shared, onboot=False):
    for vmid in IDS:
        require(current(vmid) == config(vmid, shared, onboot), f"Changed VM {vmid}")


def set_args(vmid, shared, onboot):
    args, = [line[6:] for line in config(vmid, shared).splitlines() if line.startswith("args: ")]
    private("qm", "set", vmid, "--args", args, "--onboot", str(int(onboot)))


def start():
    check_config(True)
    try:
        for vmid in IDS:
            set_args(vmid, False, True)
        check_config(False, True)
        for vmid in IDS:
            private(str(NATIVE / "snippets/nvkvm-pve-pool.py"), vmid, "pre-start")
        private("pvenode", "startall", "--vms", FILTER)
    finally:
        failures = []
        for vmid in IDS:
            try:
                if current(vmid) == config(vmid, False, True):
                    private("qm", "set", vmid, "--onboot", "0")
            except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
                failures.append(str(error))
        require(not failures, f"Check autostart flags {failures}")
    check_config(False)


def restore():
    # Permit a mix after a partial configuration change, only while idle.
    for vmid in IDS:
        require(current(vmid) in (config(vmid, True), config(vmid, False),
                                  config(vmid, False, True)), f"Unexpected config {vmid}")
    for vmid in IDS:
        if current(vmid) != config(vmid, True):
            set_args(vmid, True, False)
    check_config(True)


def running(shared):
    pve_status.verify("managed")
    check_config(shared)
    for vmid in IDS:
        pid = int((PRIVATE / f"runtime/{vmid}.pid").read_text())
        proc = Path(f"/proc/{pid}")
        args = (proc / "cmdline").read_bytes().decode().split("\0")
        require(args.count("-virtfs") == int(shared), f"Unexpected share for {vmid}")
        disk = NATIVE / f"images/{vmid}/vm-{vmid}-disk-0.qcow2"
        require(any(fd.resolve() == disk for fd in (proc / "fd").iterdir()),
                f"Disk not open for {vmid}")


def run(action):
    if action in ("shutdown", "start", "restore"):
        finished(PHASE / "managed39")
    manager()
    hook = "nvkvm-pve-pool.py"
    require((NATIVE / "snippets" / hook).read_bytes() ==
            (PHASE / "release33/extracted/usr/libexec" / hook).read_bytes(), "Hook changed")
    if action in ("check", "shutdown"):
        running(True)
        private("perl", str(Path(__file__).with_name("pve_no_share.pl").resolve()), "--check")
        if action == "shutdown":
            private("pvenode", "stopall", "--vms", FILTER, "--force-stop", "0", "--timeout", "60")
            pve_status.verify("idle")
    elif action == "status":
        running(False)
    else:
        pve_status.verify("idle")
        if action == "start":
            start()
            running(False)
        elif action == "restore":
            restore()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True, choices=("check", "shutdown", "start", "status", "restore"))
    stage = parser.parse_args().stage
    try:
        run(stage)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"FAIL {error}")
    print("PASS", stage)
