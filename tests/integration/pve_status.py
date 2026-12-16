#!/usr/bin/python3
# ABOUTME: Show the pve01 trial across the host and private Proxmox registries.
# ABOUTME: Match the patched KVM processes to their actual Linux GPU pool leases.
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

BASE = Path("/dev/shm/nv-stable")
PRIVATE = BASE / "runC10"
OLD = BASE / "pool"
NEW = Path("/run/nvkvm/gpu0.pool")
GUESTS = [(9024, 999045, 4096), (9030, 999046, 3072), (9038, 999047, 2048)]


def ranges(records, key):
    found = []
    for line in records.splitlines():
        fields = line.split()
        if "OFDLCK" not in fields or "WRITE" not in fields:
            continue
        device, first, last = fields[-3:]
        major, minor, inode = device.split(":")
        if (int(major, 16), int(minor, 16), int(inode)) == key:
            found.append((int(first), int(last)))
    return sorted(found)


def check_leases(actual, owners, capacity):
    expected = []
    for budget, locks in owners:
        if sum(end - start + 1 for start, end in locks) != budget:
            raise RuntimeError(f"Expected {budget} MiB, found locks {locks}")
        expected.extend(locks)
    if sorted(expected) != sorted(actual):
        raise RuntimeError(f"Pool locks {actual} differ from process locks {expected}")
    previous = -1
    for start, end in sorted(actual):
        if not previous < start <= end < capacity:
            raise RuntimeError(f"Invalid reservation {start}..{end} in {capacity} MiB")
        previous = end


def inventory(prefix):
    data = subprocess.check_output(
        [*prefix, "pvesh", "get", "/nodes/pve01/qemu", "--output-format", "json"],
        timeout=20,
    )
    return {int(row["vmid"]): row for row in json.loads(data)}


def process_leases(pid, pool, key, budget):
    proc = Path("/proc") / str(pid)
    if not (proc / "exe").samefile(BASE / "pve-trial2/usr/bin/kvm"):
        raise RuntimeError(f"Unexpected KVM executable for PID {pid}")
    args = (proc / "cmdline").read_bytes().decode().split("\0")
    device = (f"virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib={budget},"
              f"vram-pool={pool}")
    if args.count(device) != 1:
        raise RuntimeError(f"PID {pid} lacks {device}")
    held = []
    for fd in (proc / "fdinfo").iterdir():
        try:
            held.extend(ranges(fd.read_text(), key))
        except FileNotFoundError:
            continue  # A transient descriptor closed during enumeration.
    return held


def verify(layout):
    manager = int((PRIVATE / "manager.pid").read_text())
    root = Path(f"/proc/{manager}/root")
    if (not (root / "run/qemu-server").samefile(PRIVATE / "runtime")
            or (root / "run").samefile("/run")
            or not (root / "usr/bin/kvm").samefile(BASE / "pve-trial2/usr/bin/kvm")):
        raise RuntimeError("Unexpected private manager mounts")
    host = inventory([])
    private = inventory(["nsenter", "-t", str(manager), "-m", "-n", "-i", "--"])
    running = {999041} if layout == "mixed" else set()
    if layout == "managed":
        running = {dest for _, dest, _ in GUESTS}
    for source, _, _ in GUESTS:
        print("Host", source, host[source]["status"])
        if host[source]["status"] != "stopped":
            raise RuntimeError(f"Registered VM {source} is active")
    for vmid in [999040, 999041, *(dest for _, dest, _ in GUESTS)]:
        status = private[vmid]["status"]
        print("Private", vmid, status, private[vmid].get("pid", ""))
        if vmid in host or status != ("running" if vmid in running else "stopped"):
            raise RuntimeError(f"Unexpected registry state for {vmid} in {layout} layout")

    for pool, path in [(OLD, OLD), (NEW, root / NEW.relative_to("/"))]:
        info = path.stat()
        key = os.major(info.st_dev), os.minor(info.st_dev), info.st_ino
        if pool == NEW and (info.st_size != 9216 or path.samefile(OLD)):
            raise RuntimeError("Expected an independent 9216 MiB private pool")
        owners = []
        if (layout == "mixed" and pool == OLD) or (layout == "managed" and pool == NEW):
            for source, dest, budget in GUESTS:
                if layout == "mixed" and source != 9038:
                    pid = int((BASE / "runC5" / f"{source}.pid").read_text())
                    label = f"Standalone {source}"
                else:
                    vmid = 999041 if layout == "mixed" else dest
                    pid = int(private[vmid]["pid"])
                    label = f"Private {vmid}"
                locks = process_leases(pid, pool, key, budget)
                print(label, "PID", pid, "MiB", budget, "ranges", locks)
                owners.append((budget, locks))
        actual = ranges(Path("/proc/locks").read_text(), key)
        check_leases(actual, owners, info.st_size)
        print(pool, sum(b for b, _ in owners), "of", info.st_size, "MiB reserved")
    if layout == "managed":
        return {int(private[vmid]["pid"]): vmid for _, vmid, _ in GUESTS}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--layout", required=True, choices=["mixed", "idle", "managed"])
    args = parser.parse_args()
    try:
        verify(args.layout)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL {error}")
    print("PASS", args.layout)
