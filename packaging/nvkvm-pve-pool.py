#!/usr/bin/python3
# ABOUTME: Prepare the pve01 budget at boot and verify it in the Proxmox hook.
# ABOUTME: Keep 1024 MiB outside the guest pool on this 10 GiB card.
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

BUDGET_MIB = 9216
POOL = Path("/run/nvkvm/gpu0.pool")
MODESET = Path("/dev/nvidia-modeset")
MODESET_DEV = os.makedev(195, 254)


def check_modeset(node):
    try:
        info = node.lstat()
    except FileNotFoundError:
        raise SystemExit(f"Missing {node}. Check nvkvm-pve-pool.service before starting graphics.")
    if not stat.S_ISCHR(info.st_mode) or info.st_rdev != MODESET_DEV:
        raise SystemExit(f"Expected character device 195:254 at {node}")
    # A node can outlive its driver. Verify the same open QEMU needs.
    os.close(os.open(node, os.O_RDWR | os.O_NOFOLLOW))


def prepare_modeset(node, devices):
    if not any(line.split() == ["195", "nvidia-modeset"] for line in devices.splitlines()):
        raise SystemExit("NVIDIA modeset driver is not registered at major 195")
    try:
        os.mknod(node, stat.S_IFCHR | 0o600, MODESET_DEV)
    except FileExistsError:
        pass
    check_modeset(node)


def guest_args(vmid):
    # Read the current section after Proxmox has applied pending changes.
    reader = """
        my $conf = PVE::QemuConfig->load_config($ARGV[0]);
        print encode_json(PVE::Tools::split_args($conf->{args} // ''));
    """
    result = subprocess.run(
        ["/usr/bin/perl", "-MPVE::QemuConfig", "-MPVE::Tools", "-MJSON::PP",
         "-e", reader, vmid],
        capture_output=True, text=True, timeout=15,
    )
    if result.returncode:
        raise SystemExit(f"Cannot read VM {vmid} arguments: {result.stderr.strip()}")
    return json.loads(result.stdout)


def check_guest_args(args):
    for option, value in zip(args, args[1:]):
        if option in ("-set", "--set") and re.search(r"\.vram-(pool|mib)=", value):
            raise SystemExit("Set GPU budgets directly on the device")
    devices = [value.split(",") for option, value in zip(args, args[1:])
               if option in ("-device", "--device") and value.startswith("virtio-nvgpu")]
    if len(devices) != 1 or devices[0][0] != "virtio-nvgpu-pci-non-transitional":
        raise SystemExit("Expected one virtio-nvgpu-pci-non-transitional device")
    pools = [field for field in devices[0] if field.startswith("vram-pool=")]
    if pools != [f"vram-pool={POOL}"]:
        raise SystemExit(f"Expected a single vram-pool={POOL} on the GPU")
    sizes = [field.split("=", 1)[1] for field in devices[0] if field.startswith("vram-mib=")]
    if (len(sizes) != 1 or not re.fullmatch(r"[1-9][0-9]{0,3}", sizes[0])
            or int(sizes[0]) > BUDGET_MIB):
        raise SystemExit(f"Expected a single decimal vram-mib from 1 to {BUDGET_MIB}")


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
    elif sys.argv[1:] == ["--prepare-modeset"]:
        prepare_modeset(MODESET, Path("/proc/devices").read_text())
    elif len(sys.argv) >= 3 and sys.argv[1].isdecimal():
        if sys.argv[2] == "pre-start":
            args = guest_args(sys.argv[1])
            check_guest_args(args)
            check_pool(POOL)
            if any(opt in ("-device", "--device") and value.split(",")[0] == "nvkvm-gpu"
                   for opt, value in zip(args, args[1:])):
                check_modeset(MODESET)
    else:
        raise SystemExit("Expected a systemd invocation or VM ID and hook phase")
