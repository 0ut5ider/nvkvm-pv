#!/usr/bin/env python3
# ABOUTME: Repeat GPU discovery across more client lifetimes than the VM table holds.
# ABOUTME: Check the device count and shutdown status on every iteration.
import ctypes


def check(function, iteration, *args):
    status = function(*args)
    if status:
        raise RuntimeError(f"cycle {iteration} {function.__name__} status {status}")


if __name__ == "__main__":
    nvml = ctypes.CDLL("libnvidia-ml.so.1")
    for cycle in range(1, 9001):
        count = ctypes.c_uint()
        check(nvml.nvmlInit_v2, cycle)
        try:
            check(nvml.nvmlDeviceGetCount_v2, cycle, ctypes.byref(count))
            if count.value != 1:
                raise RuntimeError(f"cycle {cycle} found {count.value} GPUs")
        finally:
            check(nvml.nvmlShutdown, cycle)
        if cycle % 500 == 0:
            print(f"PASS {cycle}", flush=True)
