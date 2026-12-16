#!/usr/bin/python3
# ABOUTME: Stage the verified pve01 QEMU pair with the boot service, guest hook and UI panel.
# ABOUTME: Build a local Debian package without enabling services or changing VMs.
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TRIAL = "11.1.3-4+nvkvm3"
STOCK = "11.1.3-4"
POOL_VERSION = "1.0-7"
UI_VERSION = "1.0-1"
HASHES = {
    TRIAL: "1860654599dc1a8ff33ccc79c3d69e625f45a8938e7cbb1c80a3d4124fc4dd5f",
    STOCK: "27fc289c4c89ffd218841365ba0c9afeeca60803014f185fe8497217527cdbb2",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_package(destination, control, files, scripts=()):
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp)
        debian = tree / "DEBIAN"
        debian.mkdir()
        (debian / "control").write_text(control)
        for name, folder, mode in files:
            target = tree / folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / "packaging" / name, target)
            target.chmod(mode)
        for name, script, mode in scripts:
            shutil.copyfile(ROOT / "packaging" / name, debian / script)
            (debian / script).chmod(mode)
        tree.chmod(0o755)
        paths = sorted((tree / "usr").rglob("*"))
        with (debian / "md5sums").open("w") as sums:
            for path in paths:
                if path.is_file():
                    checksum = hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
                    print(checksum, path.relative_to(tree), sep="  ", file=sums)
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", tree, destination],
                       check=True, env=dict(os.environ, SOURCE_DATE_EPOCH="1797292800"))


def build_pool(destination):
    build_package(destination, f"""Package: nvkvm-pve-pool
Version: {POOL_VERSION}
Architecture: all
Maintainer: Local Proxmox trial <root@localhost>
Depends: python3, kmod, nvidia-modprobe, pve-qemu-kvm (= {TRIAL})
Description: Fixed 9 GiB guest pool and startup check for pve01
 The operator enables the boot service and attaches the hook separately.
""", [
        ("nvkvm-pve-pool.py", "usr/libexec", 0o755),
        ("nvkvm-pve-pool.service", "usr/lib/systemd/system", 0o644),
    ])


def build_ui(destination):
    build_package(destination, f"""Package: nvkvm-pve-ui
Version: {UI_VERSION}
Architecture: all
Maintainer: Local Proxmox trial <root@localhost>
Depends: python3, pve-manager, nvkvm-pve-pool (= {POOL_VERSION})
Description: GPU (nvkvm) panel in the Proxmox VM view for pve01
 The panel sets the nvkvm GPU budget in a VM's args line. A file trigger
 adds the panel again after a pve-manager upgrade replaces the page template.
""", [
        ("nvkvm-pve-ui.py", "usr/libexec", 0o755),
        ("nvkvm-pve-ui.js", "usr/share/pve-manager/js", 0o644),
    ], [
        ("nvkvm-pve-ui.postinst", "postinst", 0o755),
        ("nvkvm-pve-ui.prerm", "prerm", 0o755),
        ("nvkvm-pve-ui.triggers", "triggers", 0o644),
    ])


def main():
    parser = argparse.ArgumentParser()
    for name in ("patched", "stock", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    inputs = [(args.patched, TRIAL, "candidate"), (args.stock, STOCK, "rollback")]
    for path, version, _ in inputs:
        if digest(path) != HASHES[version]:
            parser.error(f"Expected the verified pve-qemu-kvm {version} package at {path}")
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new output directory")
    os.umask(0o022)
    args.output.mkdir()
    for path, version, folder in inputs:
        directory = args.output / folder
        directory.mkdir()
        target = directory / f"pve-qemu-kvm_{version}_amd64.deb"
        shutil.copyfile(path, target)
        if digest(target) != HASHES[version]:
            raise SystemExit(f"Package changed while staging {path}")
    build_pool(args.output / "candidate" / f"nvkvm-pve-pool_{POOL_VERSION}_all.deb")
    build_ui(args.output / "candidate" / f"nvkvm-pve-ui_{UI_VERSION}_all.deb")
    with (args.output / "SHA256SUMS").open("x") as sums:
        for path in sorted(args.output.glob("*/*.deb")):
            print(digest(path), path.relative_to(args.output), sep="  ", file=sums)


if __name__ == "__main__":
    main()
