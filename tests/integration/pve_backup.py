# ABOUTME: Verify a Proxmox QEMU package with a synthetic disk and the VMA tool.
# ABOUTME: Use a private paused machine with no registered VM disks or network.
import argparse
import filecmp
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time


def call(process, operation, **arguments):
    request = dict(execute=operation, arguments=arguments)
    print(json.dumps(request), file=process.stdin, flush=True)
    while True:
        message = json.loads(process.stdout.readline())
        if "event" not in message:
            if "error" in message:
                raise RuntimeError(message)
            return message["return"]


def backup(root, disk, archive, version):
    command = [
        root / "bin/kvm", "-L", root / "share/kvm",
        "-machine", "q35+pve0", "-enable-kvm", "-S", "-display", "none",
        "-nodefaults", "-nic", "none", "-m", "256",
        "-drive", f"file={disk.name},if=none,format=raw,id=drive-virtio0",
        "-device", "virtio-blk-pci,drive=drive-virtio0", "-qmp", "stdio",
    ]
    with subprocess.Popen(command, cwd=disk.parent, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as process:
        try:
            actual = json.loads(process.stdout.readline())["QMP"]["version"]["package"]
            if actual != version:
                raise RuntimeError(f"unexpected package {actual}")
            call(process, "qmp_capabilities")
            print(actual, call(process, "query-proxmox-support"))
            call(process, "backup", **{"backup-file": str(archive),
                                       "format": "vma", "devlist": "drive-virtio0"})
            for _ in range(100):
                time.sleep(0.1)
                result = call(process, "query-backup")
                if result.get("status") != "active":
                    break
            print(result)
            if result.get("status") != "done":
                raise RuntimeError("backup incomplete")
            call(process, "quit")
            process.wait(timeout=5)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            raise RuntimeError(f"QEMU exited with {process.returncode}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extracted", type=Path, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    root = args.extracted.resolve(strict=True) / "usr"
    if root == Path("/usr"):
        parser.error("use a separately extracted package")
    for binary in ("kvm", "vma"):
        if not (root / "bin" / binary).resolve(strict=True).is_relative_to(root):
            parser.error("binary outside extracted package")
    vma = root / "bin/vma"
    with tempfile.TemporaryDirectory(prefix="pve-backup-") as name:
        work = Path(name).resolve()
        disk = work / "source.raw"
        archive = work / "trial.vma"
        with disk.open("xb") as stream:
            for _ in range(32):
                stream.write(os.urandom(4096))
                stream.write(bytes(1024 * 1024 - 4096))
        backup(root, disk, archive, args.version)
        subprocess.run([vma, "verify", archive], check=True)
        subprocess.run([vma, "extract", archive, work / "restored"], check=True)
        copy, = (work / "restored").glob("*.raw")
        if not filecmp.cmp(disk, copy, shallow=False):
            raise RuntimeError("restored contents differ")
        print("PASS restored", copy.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
