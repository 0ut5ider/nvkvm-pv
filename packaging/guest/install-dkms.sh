#!/bin/bash
# ABOUTME: Install the nvkvm guest module with DKMS on a guest that cannot use the Debian package (Fedora, Ubuntu).
# ABOUTME: Usage: sudo bash packaging/guest/install-dkms.sh, from a source tree. Needs dkms and headers for the running kernel.
set -euo pipefail
refuse() { echo "nvkvm guest install requires $1" >&2; exit 1; }
[[ $EUID == 0 ]] || refuse "root"
tree=$(cd "$(dirname "$0")/../.." && pwd)
version=$(sed -n '1s/.*(\(.*\)).*/\1/p' "$tree/packaging/guest/debian/changelog")
[[ -n $version && -d $tree/src/guest ]] || refuse "the nvkvm source tree"
command -v dkms >/dev/null || refuse "dkms"
[[ -d /lib/modules/$(uname -r)/build ]] || refuse "headers for the running kernel $(uname -r)"
grep -qx 'virtio:d00000032v00001AF4' /sys/bus/virtio/devices/*/modalias 2>/dev/null || refuse "the nvkvm virtio device"
! grep -Eq '^(nouveau|nvidia(_[^ ]+)?) ' /proc/modules || refuse "a guest without loaded native GPU drivers"
[[ -z $(dkms status nvkvm-guest) ]] || refuse "no earlier nvkvm-guest in DKMS (dkms remove nvkvm-guest/VERSION --all)"

source=/usr/src/nvkvm-guest-$version
[[ ! -e $source ]] || refuse "no earlier $source"
install -d "$source/src"
cp -r "$tree"/src/{abi,common,guest} "$source/src/"
sed "s/#MODULE_VERSION#/$version/" "$tree/packaging/guest/debian/dkms" > "$source/dkms.conf"
dkms install "nvkvm-guest/$version"
install -m 644 "$tree/packaging/guest/debian/policy/nvkvm-guest.conf" /etc/modprobe.d/nvkvm-guest.conf
install -m 644 "$tree/packaging/guest/debian/boot/nvkvm-guest.conf" /etc/modules-load.d/nvkvm-guest.conf
if command -v dracut >/dev/null; then dracut --force --regenerate-all; else update-initramfs -u -k all; fi
echo "Installed nvkvm-guest $version. Install the NVIDIA user libraries of the host driver version, then reboot."
