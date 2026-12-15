#!/usr/bin/python3
# ABOUTME: Prepare the pve01 budget at boot and verify it in the Proxmox hook.
# ABOUTME: Keep 1024 MiB outside the guest pool on this 10 GiB card.
import os
import stat
import sys
from pathlib import Path

BUDGET_MIB = 9216


def check_pool(pool):
    try:
        info = pool.lstat()
    except FileNotFoundError:
        raise SystemExit(f"Missing GPU pool at {pool}")
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
        raise SystemExit(f"Expected a private regular file at {pool}")
    if info.st_size != BUDGET_MIB:
        raise SystemExit(f"Expected {BUDGET_MIB} bytes at {pool}, found {info.st_size}. "
                         "Refusing to resize.")


def prepare_pool(pool):
    try:
        fd = os.open(pool, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        check_pool(pool)
        return
    try:
        os.ftruncate(fd, BUDGET_MIB)
    finally:
        os.close(fd)
    check_pool(pool)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        prepare_pool(Path(os.environ["RUNTIME_DIRECTORY"]) / "gpu0.pool")
    elif len(sys.argv) >= 3 and sys.argv[1].isdecimal():
        if sys.argv[2] == "pre-start":
            check_pool(Path("/run/nvkvm/gpu0.pool"))
    else:
        raise SystemExit("Expected a systemd invocation or VM ID and hook phase")
