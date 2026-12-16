#!/usr/bin/python3
# ABOUTME: Prepare the guest GPU memory pool at boot, check GPU VMs before start, and report pool status.
# ABOUTME: The pool is GPU 0's memory minus a host reserve; a VM that does not fit in the free pool does not start.
import ctypes
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

POOL = Path("/run/nvkvm/gpu0.pool")
CONFIG = Path("/etc/nvkvm/pve.conf")
HELPER = Path("/usr/libexec/nvkvm-pve-pool.py")
DEFAULT_RESERVE_MIB = 1024
# The packaged QEMU accepts a vram-pool budget only on this driver (src/qemu/virtio_nvgpu.c).
SUPPORTED_DRIVER = "595.91.07"
# Each setting in CONFIG: (allowed value, default).
SETTINGS = {
    "host_reserve_mib": (r"0|[1-9][0-9]{0,6}", str(DEFAULT_RESERVE_MIB)),
    "hookscript": (r"[A-Za-z][A-Za-z0-9_.-]*:snippets/[A-Za-z0-9_.-]+", "local:snippets/nvkvm-pve-pool.py"),
}
# QEMU refuses a pool file larger than this (src/qemu/nvkvm_vram.h).
MAX_POOL_MIB = 1048576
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


def read_setting(config, key):
    pattern, default = SETTINGS[key]
    try:
        text = config.read_text()
    except FileNotFoundError:
        return default
    for line in text.splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name.strip() == key:
            value = value.strip()
            if not re.fullmatch(pattern, value):
                raise SystemExit(f"{key} in {config} is not valid: {value!r}")
            return value
    return default


def write_setting(config, key, value):
    """Sets one key in CONFIG and keeps every other line."""
    pattern, _ = SETTINGS[key]
    value = str(value)
    if not re.fullmatch(pattern, value):
        raise SystemExit(f"{key} is not valid: {value!r}")
    try:
        lines = config.read_text().splitlines()
    except FileNotFoundError:
        lines = ["# nvkvm settings for this Proxmox host. host_reserve_mib takes effect at the next host boot."]
    replaced = False
    for i, line in enumerate(lines):
        name, sep, _ = line.strip().partition("=")
        if sep and name.strip() == key:
            lines[i] = f"{key}={value}"
            replaced = True
    if not replaced:
        lines.append(f"{key}={value}")
    config.parent.mkdir(mode=0o755, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=config.parent, prefix=".pve.conf.")
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write("\n".join(lines) + "\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, config)
    except BaseException:
        os.unlink(tmp)
        raise


def read_reserve(config):
    return int(read_setting(config, "host_reserve_mib"))


def write_reserve(config, reserve, total_mib):
    if not re.fullmatch(r"0|[1-9][0-9]{0,6}", str(reserve)) or int(reserve) >= total_mib:
        raise SystemExit(f"The host reserve must be a whole number of MiB below the GPU's {total_mib} MiB")
    write_setting(config, "host_reserve_mib", int(reserve))


def driver_version(proc_text):
    """Returns the driver version from /proc/driver/nvidia/version."""
    match = re.search(r"Kernel Module(?: for \S+)?\s+([0-9]+\.[0-9.]+)\s", proc_text)
    if not match:
        raise SystemExit("Cannot read the NVIDIA driver version. Is the NVIDIA driver loaded?")
    return match.group(1)


def check_driver(version):
    if version != SUPPORTED_DRIVER:
        raise SystemExit(f"Host NVIDIA driver {version} is not supported by this nvkvm QEMU, which needs "
                         f"{SUPPORTED_DRIVER}. GPU VMs cannot start until the driver or nvkvm matches.")


def hookscript_path(volid):
    result = subprocess.run(["/usr/sbin/pvesm", "path", volid], capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise SystemExit(f"Cannot resolve hookscript {volid}: {result.stderr.strip()}")
    return Path(result.stdout.strip())


def check_hookscript(volid, path, helper=HELPER):
    if not path.exists():
        raise SystemExit(f"Hookscript {volid} does not exist. Run {HELPER} --install-hookscript.")
    if os.path.realpath(path) != os.path.realpath(helper):
        raise SystemExit(f"Hookscript {volid} ({path}) is not a link to {helper}.")


def install_hookscript(volid, path, helper=HELPER):
    """Links the snippet volume to the packaged helper, so it updates with the package."""
    if path.is_symlink() or path.exists():
        check_hookscript(volid, path, helper)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(helper)
    check_hookscript(volid, path, helper)


def pool_size(total_mib, reserve_mib):
    size = min(total_mib - reserve_mib, MAX_POOL_MIB)
    if size < 1:
        raise SystemExit(f"A {reserve_mib} MiB host reserve leaves no guest pool on a {total_mib} MiB GPU")
    return size


class _Memory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


def gpu_info():
    """Returns name, driver version and memory of GPU 0 from NVML."""
    nvml = ctypes.CDLL("libnvidia-ml.so.1")
    if nvml.nvmlInit_v2():
        raise SystemExit("NVML did not start. Is the NVIDIA driver loaded?")
    try:
        handle = ctypes.c_void_p()
        memory = _Memory()
        name = ctypes.create_string_buffer(96)
        driver = ctypes.create_string_buffer(80)
        count = ctypes.c_uint()
        for result in (nvml.nvmlDeviceGetCount_v2(ctypes.byref(count)),
                       nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)),
                       nvml.nvmlDeviceGetMemoryInfo(handle, ctypes.byref(memory)),
                       nvml.nvmlDeviceGetName(handle, name, 96),
                       nvml.nvmlSystemGetDriverVersion(driver, 80)):
            if result:
                raise SystemExit(f"NVML returned error {result} for GPU 0")
        return {"gpu": name.value.decode(), "driver": driver.value.decode(), "gpus": count.value,
                "total_mib": memory.total >> 20, "used_mib": memory.used >> 20}
    finally:
        nvml.nvmlShutdown()


def held_mib(pool, locks):
    """Adds up the pool bytes (one byte per MiB) that running QEMU processes hold as OFD locks."""
    info = pool.stat()
    device = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
    ranges = []
    for line in locks.splitlines():
        fields = line.split()
        # Lines with "->" are waiters, not holders.
        if len(fields) < 8 or "->" in fields or fields[1] != "OFDLCK" or fields[5] != device:
            continue
        end = info.st_size - 1 if fields[7] == "EOF" else int(fields[7])
        ranges.append((int(fields[6]), min(end, info.st_size - 1)))
    held = 0
    reach = -1
    for start, end in sorted(ranges):
        start = max(start, reach + 1)
        if end >= start:
            held += end - start + 1
            reach = end
    return held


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


def check_guest_args(args, pool_mib):
    """Returns the VM's GPU budget in MiB after checking its one nvkvm device."""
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
    if (len(sizes) != 1 or not re.fullmatch(r"[1-9][0-9]{0,6}", sizes[0])
            or int(sizes[0]) > pool_mib):
        raise SystemExit(f"Expected a single decimal vram-mib from 1 to {pool_mib}")
    return int(sizes[0])


def check_pool(pool):
    """Returns the pool size in MiB after checking that the pool is a private regular file."""
    try:
        info = pool.lstat()
    except FileNotFoundError:
        raise SystemExit(f"Missing GPU pool at {pool}. Check nvkvm-pve-pool.service.")
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
        raise SystemExit(f"Expected a private regular file at {pool}")
    if not 1 <= info.st_size <= MAX_POOL_MIB:
        raise SystemExit(f"Expected 1 to {MAX_POOL_MIB} bytes at {pool}, found {info.st_size}")
    return info.st_size


def check_fits(vmid, budget, pool_mib, held):
    free = pool_mib - held
    if budget > free:
        raise SystemExit(f"VM {vmid} needs {budget} MiB of GPU memory, but only {free} of {pool_mib} MiB "
                         f"are free. Running GPU VMs hold {held} MiB. Stop one or lower this VM's budget.")


def prepare_pool(pool, size):
    try:
        fd = os.open(pool, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        current = check_pool(pool)
        if current != size:
            # QEMU holds leases on this inode, so it is never resized while the host runs.
            print(f"The GPU pool stays at {current} MiB until the next boot ({size} MiB configured).")
        return
    try:
        os.ftruncate(fd, size)
    finally:
        os.close(fd)
    check_pool(pool)


def proc_version():
    return Path("/proc/driver/nvidia/version").read_text()


def status(pool, config, locks, resolve=hookscript_path, proc_version=proc_version):
    report = {"host_reserve_mib": None, "pool_mib": None, "held_mib": None,
              "free_mib": None, "next_pool_mib": None, "hookscript": None,
              "supported_driver": SUPPORTED_DRIVER}
    try:
        report["hookscript"] = read_setting(config, "hookscript")
        check_hookscript(report["hookscript"], resolve(report["hookscript"]))
    except (OSError, SystemExit, subprocess.SubprocessError) as error:
        report["hookscript_error"] = str(error)
    try:
        check_driver(driver_version(proc_version()))
    except (OSError, SystemExit) as error:
        report["driver_error"] = str(error)
    try:
        report["host_reserve_mib"] = read_reserve(config)
    except SystemExit as error:
        # Report the live pool anyway, so the node panel can show it and save a corrected reserve.
        report["reserve_error"] = str(error)
    try:
        report.update(gpu_info())
        if report["host_reserve_mib"] is not None:
            report["next_pool_mib"] = pool_size(report["total_mib"], report["host_reserve_mib"])
    except (OSError, SystemExit) as error:
        report["gpu_error"] = str(error)
    try:
        report["pool_mib"] = check_pool(pool)
        report["held_mib"] = held_mib(pool, locks)
        report["free_mib"] = report["pool_mib"] - report["held_mib"]
    except SystemExit as error:
        report["pool_error"] = str(error)
    return report


def main(argv):
    if len(argv) == 1:
        total = gpu_info()["total_mib"]
        prepare_pool(Path(os.environ["RUNTIME_DIRECTORY"]) / "gpu0.pool", pool_size(total, read_reserve(CONFIG)))
    elif argv[1:] == ["--prepare-modeset"]:
        prepare_modeset(MODESET, Path("/proc/devices").read_text())
    elif argv[1:] == ["--status"]:
        print(json.dumps(status(POOL, CONFIG, Path("/proc/locks").read_text())))
    elif len(argv) == 3 and argv[1] == "--set-reserve":
        write_reserve(CONFIG, argv[2], gpu_info()["total_mib"])
    elif len(argv) == 3 and argv[1] == "--set-hookscript":
        write_setting(CONFIG, "hookscript", argv[2])
    elif argv[1:] == ["--install-hookscript"]:
        volid = read_setting(CONFIG, "hookscript")
        install_hookscript(volid, hookscript_path(volid))
        print(f"Hookscript {volid} links to {HELPER}")
    elif len(argv) >= 3 and argv[1].isdecimal():
        if argv[2] == "pre-start":
            check_driver(driver_version(proc_version()))
            args = guest_args(argv[1])
            pool_mib = check_pool(POOL)
            budget = check_guest_args(args, pool_mib)
            check_fits(argv[1], budget, pool_mib, held_mib(POOL, Path("/proc/locks").read_text()))
            if any(opt in ("-device", "--device") and value.split(",")[0] == "nvkvm-gpu"
                   for opt, value in zip(args, args[1:])):
                check_modeset(MODESET)
    else:
        raise SystemExit("Expected a systemd invocation, --status, --set-reserve MIB, --set-hookscript VOLID, "
                         "--install-hookscript, "
                         "or VM ID and hook phase")


if __name__ == "__main__":
    main(sys.argv)
