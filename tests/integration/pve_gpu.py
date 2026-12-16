#!/usr/bin/python3
# ABOUTME: Report physical GPU use separately from private Proxmox pool reservations.
# ABOUTME: Attribute NVIDIA process memory to verified QEMU PIDs and direct children.
import argparse
import contextlib
import ctypes as c
import json
from pathlib import Path
import subprocess
import sys
import time

import pve_status

UNKNOWN = 2**64 - 1


class Process(c.Structure):
    _fields_ = [("pid", c.c_uint), ("used", c.c_ulonglong),
                ("gpu_instance", c.c_uint), ("compute_instance", c.c_uint)]


class Memory(c.Structure):
    _fields_ = [(name, c.c_ulonglong) for name in ("total", "free", "used")]


class Utilization(c.Structure):
    _fields_ = [("gpu", c.c_uint), ("memory", c.c_uint)]


class Reading(c.Structure):
    _fields_ = [("pid", c.c_uint), ("timestamp", c.c_ulonglong),
                ("sm", c.c_uint), ("memory", c.c_uint),
                ("encoder", c.c_uint), ("decoder", c.c_uint)]


def activity(owners, before, after, rows, start, end):
    latest = {}
    for row in rows:
        if start < row.timestamp <= end:
            if row.pid not in latest or row.timestamp > latest[row.pid].timestamp:
                latest[row.pid] = row
    result = {vmid: [] for vmid in owners.values()}
    for pid, identity in sorted(after.items()):
        vmid = owners.get(pid, owners.get(identity[0]))
        if vmid is None:
            continue
        row = latest.get(pid) if before.get(pid) == identity else None
        result[vmid].append({
            "pid": pid,
            "timestamp_us": row.timestamp if row is not None else None,
            "sm_percent": row.sm if row is not None and row.sm <= 100 else None,
        })
    return result


def account(owners, parents, compute, graphics):
    totals = dict.fromkeys(owners.values(), 0)
    other = 0
    seen = {}
    for pid, used in compute + graphics:
        if used == UNKNOWN or pid not in parents:
            raise RuntimeError(f"Incomplete GPU sample for PID {pid}")
        if pid in seen:
            if used != seen[pid]:
                raise RuntimeError(f"GPU usage changed between queries for PID {pid}")
            continue
        seen[pid] = used
        vmid = owners.get(pid, owners.get(parents[pid]))
        if vmid is None:
            other += used
        else:
            totals[vmid] += used
    return totals, other


def check(code):
    if code:
        raise RuntimeError(f"NVML error {code}")


def processes(query, device):
    # Reject an insufficient buffer instead of publishing a partial count.
    rows = (Process * 1024)()
    count = c.c_uint(len(rows))
    check(query(device, c.byref(count), rows))
    return [(row.pid, row.used) for row in rows[:count.value]]


def identity(pid):
    # The comm field in /proc/PID/stat can contain spaces and parentheses.
    stat = Path(f"/proc/{pid}/stat").read_text()
    fields = stat.rsplit(")", 1)[1].split()
    return int(fields[1]), int(fields[19])  # Parent PID and start ticks.


def snapshot(lib, device):
    compute = processes(lib.nvmlDeviceGetComputeRunningProcesses_v3, device)
    graphics = processes(lib.nvmlDeviceGetGraphicsRunningProcesses_v3, device)
    live = {pid: identity(pid) for pid in {p for p, _ in compute + graphics}}
    return compute, graphics, live


def sample(lib, device, owners, include_activity=False):
    memory = Memory()
    util = Utilization()
    if include_activity:
        _, _, before = snapshot(lib, device)
        start = time.time_ns() // 1000
        time.sleep(1.5)
        rows = (Reading * 4096)()
        count = c.c_uint(len(rows))
        code = lib.nvmlDeviceGetProcessUtilization(
            device, rows, c.byref(count), c.c_ulonglong(start))
        if code == 6:  # NVML_ERROR_NOT_FOUND leaves the capacity unchanged.
            count.value = 0
        else:
            check(code)
        end = time.time_ns() // 1000
    compute, graphics, live = snapshot(lib, device)
    parents = {pid: info[0] for pid, info in live.items()}
    totals, other = account(owners, parents, compute, graphics)
    check(lib.nvmlDeviceGetMemoryInfo(device, c.byref(memory)))
    check(lib.nvmlDeviceGetUtilizationRates(device, c.byref(util)))
    for pid, vmid in owners.items():
        current = (pve_status.PRIVATE / f"runtime/{vmid}.pid").read_text()
        if int(current) != pid:
            raise RuntimeError(f"VM {vmid} changed during sampling")
    report = {
        "time": time.time(),
        "gpu_busy_percent": util.gpu,
        "total_bytes": memory.total,
        "used_bytes": memory.used,
        "other_process_bytes": other,
        "guests": [
            {"vmid": vmid, "reserved_mib": mib, "process_bytes": totals[vmid]}
            for _, vmid, mib in pve_status.GUESTS
        ],
    }
    if include_activity:
        readings = activity(owners, before, live, rows[:count.value], start, end)
        report["activity_window_us"] = [start, end]
        for guest in report["guests"]:
            guest["activity"] = readings[guest["vmid"]]
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--activity", action="store_true",
                        help="wait 1.5 seconds for fresh per-process GPU activity")
    args = parser.parse_args()
    with contextlib.redirect_stdout(sys.stderr):
        owners = pve_status.verify("managed")
    lib = c.CDLL("libnvidia-ml.so.1")
    check(lib.nvmlInit_v2())
    try:
        count = c.c_uint()
        check(lib.nvmlDeviceGetCount_v2(c.byref(count)))
        if count.value != 1:
            raise RuntimeError("Expected exactly one NVIDIA GPU on pve01")
        device = c.c_void_p()
        check(lib.nvmlDeviceGetHandleByIndex_v2(0, c.byref(device)))
        result = sample(lib, device, owners, args.activity)
    finally:
        check(lib.nvmlShutdown())
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, AttributeError,
            subprocess.SubprocessError) as error:
        sys.exit(f"FAIL {error}")
