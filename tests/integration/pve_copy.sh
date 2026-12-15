#!/bin/bash
# ABOUTME: Exercise offline disk staging on synthetic raw and qcow2 sources.
# ABOUTME: Use a fresh directory and keep all images for inspection.
set -euo pipefail
[[ $# == 2 && $1 == --work && -d $2 && $EUID == 0 ]]
copy=$(realpath "$(dirname "$0")/pve_copy.py")
work=$(mktemp -d "$2/copy.XXXXXXXX")
cd "$work"
echo "Keeping synthetic disks in $PWD"
mkdir images
qemu-img create -f qcow2 media.qcow2 32G
qemu-io -f qcow2 -c 'write -P 0x35 32767M 1M' media.qcow2
stage() {
    python3 "$copy" --images images --vmid "$1" --source "$2" "${@:3}"
}
reject() {
    local expected=$1 log
    shift
    if log=$(stage "$@" 2>&1); then
        echo "Unexpected success for $*" >&2
        exit 1
    fi
    grep -F "$expected" <<<"$log"
}
stage 999047 media.qcow2 --standalone
qemu-io -f qcow2 -c 'read -P 0x35 32767M 1M' images/999047/vm-999047-disk-0.qcow2
reject 'Destination exists' 999047 media.qcow2 --standalone
reject 'Disk in use' 999046 media.qcow2 --standalone 9<media.qcow2
qemu-img snapshot -c internal media.qcow2
reject 'without internal snapshots' 999046 media.qcow2 --standalone
test ! -e images/999046
qemu-img create -f raw base.raw 32G
qemu-io -f raw -c 'write -P 0x36 0 1M' base.raw
qemu-img create -f qcow2 -F raw -b "$PWD/base.raw" desktop.qcow2
qemu-io -f qcow2 -c 'write -P 0x37 4M 1M' desktop.qcow2
reject 'Expected a standalone qcow2 disk' 999045 desktop.qcow2 --standalone
reject 'Unexpected raw base' 999045 desktop.qcow2 --base media.qcow2
test ! -e images/999045
stage 999045 desktop.qcow2 --base base.raw
qemu-io -f qcow2 -c 'read -P 0x36 0 1M' -c 'read -P 0x37 4M 1M' images/999045/vm-999045-disk-0.qcow2
echo PASS
