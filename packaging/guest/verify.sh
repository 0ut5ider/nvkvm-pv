#!/bin/bash
# ABOUTME: Check Debian DKMS state and boot policy for each requested guest kernel.
# ABOUTME: Report stale module files or exclusions after package removal.
set -euCo pipefail
if [[ $# -lt 2 || ! $1 =~ ^(installed|removed)$ ]]; then
    echo "Usage: bash verify.sh installed|removed KERNEL [KERNEL ...]" >&2
    exit 2
fi
state=$1
shift
if [[ $state == installed ]]; then
    version=$(dpkg-query -W -f='${Version}' nvkvm-guest-dkms)
    test "$(dpkg-query -W -f='${db:Status-Status}' nvkvm-guest-dkms)" = installed
    grep -Fxq nvkvm_guest /usr/lib/modules-load.d/nvkvm-guest.conf
    test -s /usr/lib/modprobe.d/nvkvm-guest.conf
else
    test ! -e /usr/lib/modules-load.d/nvkvm-guest.conf
    test ! -e /usr/lib/modprobe.d/nvkvm-guest.conf
fi
for kernel in "$@"; do
    [[ $kernel =~ ^[0-9][a-zA-Z0-9.+_-]+$ ]] || exit 2
    echo "Checking $kernel ($state)"
    files=$(lsinitramfs "/boot/initrd.img-$kernel")
    status=$(dkms status -m nvkvm-guest -k "$kernel")
    if [[ $state == installed ]]; then
        grep -Fx "nvkvm-guest/$version, $kernel, x86_64: installed" <<<"$status"
        [[ $(modinfo -k "$kernel" -F vermagic nvkvm_guest) == "$kernel "* ]]
        grep -E '^(usr/)?lib/modprobe.d/nvkvm-guest\.conf$' <<<"$files"
    else
        test -z "$status"
        if modinfo -k "$kernel" -n nvkvm_guest 2>/dev/null ||
           grep -F 'nvkvm-guest.conf' <<<"$files"; then
            echo "Stale guest module or policy for $kernel" >&2
            exit 1
        fi
    fi
done
echo PASS
