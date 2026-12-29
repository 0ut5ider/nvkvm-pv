# Debian 13 guest module

Use a dedicated amd64 guest with a virtual NVIDIA display device and the
NVKVM virtio device. The package excludes native NVIDIA and nouveau
modules throughout the guest. Keep the guest disk disposable during
testing. Do not install this package on the Proxmox host.

## Build

Install build-essential, debhelper, dh-dkms and git on a Debian 13
builder. From the repository root, use a clean export of the commit
that matches QEMU. The build needs no GPU or NVIDIA libraries.

```bash
set -eu -o pipefail
work=$(mktemp -d)
mkdir "$work/build"
git archive HEAD src/abi src/common src/guest LICENSE NOTICE packaging/guest/debian |
    tar -x -C "$work/build"
cd "$work/build"
cp -a packaging/guest/debian .
dpkg-buildpackage -us -uc -b
ls -l "$work"/*.deb
```

The output is a local unsigned package. It contains the guest sources,
the DKMS configuration and the module loading rules. Increment the
native version in debian/changelog when changing the package or module.

## Install

1. Start a clean guest without the GPU. Follow the [Debian dependency
   instructions](../../tests/integration/desktop/README.md#clean-debian-13-guest)
   through installation of the matching NVIDIA libraries. Also install
   dkms and linux-headers-amd64.
2. Shut down the guest, attach the two virtual GPU devices and boot.
   Skip the manual module installer. The package rejects a guest with
   policy files or a module from the manual installer.
3. Copy the package into the guest. In the directory with the single
   package, run `sudo apt install ./nvkvm-guest-dkms_*_amd64.deb`.
   Verify that `dkms status` reports the running kernel as installed.
4. Reboot. Before running a GPU client check
   `cat /sys/module/nvkvm_guest/srcversion` and
   `modinfo -n nvkvm_guest`. The path must include `updates/dkms`.
   Run the CUDA readback and OpenGL checks from the desktop instructions.

Install matching headers with each kernel. Check the DKMS status for
the target kernel before selecting it at boot. Keep a known working
kernel available. This procedure assumes the test guest accepts the
DKMS signing key. Secure Boot was not tested.

Copy verify.sh to the guest. From its directory, run the following
check for the running kernel. Append each additional kernel release
as a separate argument. The check reads the installed modules and
boot images. Boot each kernel to check the actual GPU.

```sh
sudo bash verify.sh installed "$(uname -r)"
```

## Fedora and Ubuntu

The Debian package does not install there. Use the source tree.

1. Update the guest and reboot. Install dkms, gcc, make and the headers for
   the running kernel (`kernel-devel` or `linux-headers-generic`).
2. Run `sudo bash packaging/guest/install-dkms.sh`. On Fedora it takes some
   minutes, because dracut rebuilds the boot images.
3. Install the user libraries of the host driver version from NVIDIA's `.run`
   file with `--no-kernel-modules --no-nouveau-check`, then reboot.

We tested Ubuntu 24.04 (kernel 6.8) and Fedora 44 (kernel 7.3.11) on
2026-12-29 with an RTX 4090. CUDA, NVENC, OptiX and Docker with the NVIDIA
container toolkit work in both. On Fedora, SELinux blocks the GPU in a
container unless you add `--security-opt label=disable`. On Fedora 44,
`vulkaninfo` crashes in the NVIDIA library. The cause is not known.

## Remove

Stop GPU applications. In the guest run `sudo apt purge nvkvm-guest-dkms`.
If this guest will have no GPU, check `systemctl is-enabled nvidia-persistenced`.
An enabled NVIDIA persistence daemon fails to start without device files.
For a dedicated guest that is retiring GPU access, run
`sudo systemctl disable --now nvidia-persistenced` before reboot.
Restore its previous enabled state with
`sudo systemctl enable --now nvidia-persistenced` once a driver and GPU
are available again.

Reboot to release any loaded module. Check `dkms status` and verify
that `/sys/module/nvkvm_guest` is absent. Removal leaves separately
installed NVIDIA libraries and their own policies in place.
Run `sudo bash verify.sh removed "$(uname -r)"` with the same additional
kernel releases before removing DKMS itself.
