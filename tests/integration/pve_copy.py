#!/usr/bin/python3
# ABOUTME: Flatten a stopped trial guest into a new Proxmox directory volume.
# ABOUTME: Check open files, the expected base and the complete virtual disk contents.
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess


def require_idle(path):
    result = subprocess.run(["fuser", path], capture_output=True, text=True, timeout=30)
    if result.returncode == 0:
        raise SystemExit(f"Disk in use: {path} (PID {result.stdout.strip()})")
    if result.returncode != 1 or result.stderr.strip():
        raise SystemExit(f"Cannot check holders of {path}: {result.stderr}")


def chain(path):
    data = subprocess.check_output([
        "qemu-img", "info", "--backing-chain", "--output=json", "-f", "qcow2", path,
    ])
    return json.loads(data)


def main():
    parser = argparse.ArgumentParser()
    for name in ("source", "images"):
        parser.add_argument("--" + name, type=Path, required=True)
    source_type = parser.add_mutually_exclusive_group(required=True)
    source_type.add_argument("--base", type=Path, help="Expected raw backing disk")
    source_type.add_argument("--standalone", action="store_true",
                             help="Require a single qcow2 file without a backing disk")
    parser.add_argument("--vmid", type=int, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Run on the host as root so fuser can see other processes")
    if not 100 <= args.vmid <= 999999999:
        parser.error("Invalid VM ID")
    source = args.source.resolve(strict=True)
    directory = args.images.resolve(strict=True) / str(args.vmid)
    if directory.exists() or directory.is_symlink():
        parser.error(f"Destination exists: {directory}")
    require_idle(source)
    if args.base:
        require_idle(args.base.resolve(strict=True))
    layers = chain(source)
    if args.standalone:
        if len(layers) != 1 or layers[0].get("backing-filename"):
            parser.error("Expected a standalone qcow2 disk")
    else:
        if (len(layers) < 2 or layers[-1]["format"] != "raw"
                or not args.base.samefile(layers[-1]["filename"])):
            parser.error("Unexpected raw base")
        layers = layers[:-1]
    size = layers[0]["virtual-size"]
    for layer in layers:
        path = Path(layer["filename"]).resolve(strict=True)
        if layer["format"] != "qcow2" or layer.get("snapshots") or layer["virtual-size"] != size:
            parser.error(f"Expected same-size qcow2 layers without internal snapshots: {path}")
        require_idle(path)
        subprocess.run(["qemu-img", "check", "-f", "qcow2", path], check=True)
    if shutil.disk_usage(directory.parent).free < size + (1 << 30):
        parser.error("Insufficient space for a full copy and 1 GiB of headroom")
    directory.mkdir(mode=0o700)
    disk = directory / f"vm-{args.vmid}-disk-0.qcow2"
    print(f"Creating {disk} from {source}", flush=True)
    subprocess.run(["qemu-img", "convert", "-f", "qcow2", "-O", "qcow2", source, disk],
                   check=True)
    copy = chain(disk)
    if len(copy) != 1 or copy[0]["virtual-size"] != size or copy[0].get("backing-filename"):
        raise SystemExit("Expected an independent disk of the original size")
    subprocess.run(["qemu-img", "check", "-f", "qcow2", disk], check=True)
    subprocess.run(["qemu-img", "compare", "-f", "qcow2", "-F", "qcow2", source, disk],
                   check=True)
    print(f"PASS verified {size} bytes from {len(layers)} qcow2 layer(s)")


if __name__ == "__main__":
    main()
