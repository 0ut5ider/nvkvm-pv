#!/bin/bash
# ABOUTME: Install the module for the running Debian kernel in a dedicated nvkvm VM.
# ABOUTME: Reject physical GPU hosts and verify native module exclusion in the initramfs.
set -euo pipefail
if [[ $# != 2 || $1 != --kernel || $2 != "$(uname -r)" || $EUID != 0 ]]; then
    echo "Run as root with --kernel and the running guest kernel release" >&2
    exit 2
fi
kernel=$2
[[ $kernel =~ ^[0-9][a-zA-Z0-9.+_-]+$ ]]
grep -qx 'virtio:d00000032v00001AF4' /sys/bus/virtio/devices/*/modalias
mapfile -t cards < <(grep -l '^0x10de$' /sys/bus/pci/devices/*/vendor)
if [[ ${#cards[@]} != 1 || $(<"${cards[0]%/*}/class") != 0x030000 ]]; then
    echo "Expected one emulated NVIDIA display device" >&2
    exit 1
fi
policy=/etc/modprobe.d/nvkvm-guest.conf
boot=/etc/modules-load.d/nvkvm-guest.conf
module=/lib/modules/$kernel/updates/nvkvm-guest.ko
initrd=/boot/initrd.img-$kernel
[[ -f $initrd && -d /lib/modules/$kernel/build ]]
udevadm settle
if grep -E '^(nouveau|nvidia(_[^ ]+)?|nvkvm_guest) ' /proc/modules; then
    echo "GPU driver already loaded. Use a clean guest." >&2
    exit 1
fi
for f in "$policy" "$boot" "$module"; do
    if [[ -e $f || -L $f ]]; then echo "Refusing to replace $f" >&2; exit 1; fi
done
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d /var/tmp/nvkvm-install.XXXXXXXX)
mkdir "$work/src"
cp -r "$root"/src/{abi,common,guest} "$work/src/"
make -s -C "$work/src/guest" -j2
ko=$work/src/guest/nvkvm-guest.ko
[[ $(modinfo -F vermagic "$ko") == "$kernel "* ]]
echo "Keeping the original $initrd in $work before updating it"
cp "$initrd" "$work/original.initrd"
for driver in nouveau nvidia nvidia_uvm nvidia_modeset nvidia_drm nvidia_peermem; do
    printf 'blacklist %s\ninstall %s /bin/false\n' "$driver" "$driver"
done >"$work/policy"
echo nvkvm_guest >"$work/boot"
install -Dm644 "$ko" "$module"
install -Dm644 "$work/policy" "$policy"
install -Dm644 "$work/boot" "$boot"
depmod -a "$kernel"
[[ $(modinfo -n nvkvm_guest) == "$module" ]]
update-initramfs -u -k "$kernel"
unmkinitramfs "$initrd" "$work/check"
image=$work/check
if [[ -d $image/main ]]; then image=$image/main; fi
cmp "$policy" "$image$policy"
modprobe -n -v nvidia | grep -F 'install /bin/false'
modprobe nvkvm_guest
udevadm settle
cat /sys/module/nvkvm_guest/srcversion
nvidia-smi -L
echo "Installed for $kernel. Reboot to verify automatic loading."
