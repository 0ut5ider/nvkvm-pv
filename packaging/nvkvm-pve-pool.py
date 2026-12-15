# ABOUTME: Create the pve01 RTX 3080 budget before Proxmox guest startup.
# ABOUTME: Keep 1024 MiB outside the guest pool on this 10 GiB card.
import os
import stat
from pathlib import Path

BUDGET_MIB = 9216
pool = Path(os.environ["RUNTIME_DIRECTORY"]) / "gpu0.pool"
try:
    fd = os.open(pool, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    info = pool.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
        raise SystemExit(f"Expected a private regular file at {pool}")
    if info.st_size != BUDGET_MIB:
        raise SystemExit(f"Expected {BUDGET_MIB} bytes at {pool}, found {info.st_size}. "
                         "Refusing to resize.")
else:
    try:
        os.ftruncate(fd, BUDGET_MIB)
    finally:
        os.close(fd)
