#!/bin/bash
# ABOUTME: Verify a media guest before and after a live Proxmox backup.
# ABOUTME: Check the recovery point against a digest saved outside the guest.
set -euo pipefail
[[ $# == 2 && $2 =~ ^[a-f0-9]{64}$ ]] || exit 2
cd /var/tmp/native-proof
case "$1" in
    --source)
        test -s after
        test "$(cat video.done)" = 0
        test "$(grep -c '^pass=100 verified$' video.log)" = 36
        test "$(grep -c '^MD5=53132447d2baa09dca743913a0beadb9$' video.log)" = 36
        ;;
    --restored)
        [[ ! -e after && ! -L after && ! -e video.done && ! -L video.done ]]
        ;;
    *) exit 2 ;;
esac
test "$(stat -c %s before)" -eq 4194304
printf '%s  before\n' "$2" | sha256sum -c -
sha256sum -c manifest
cat /proc/sys/kernel/random/boot_id /sys/module/nvkvm_guest/srcversion
nvidia-smi --query-gpu=memory.free --format=csv,noheader
timeout -k 3 30 /var/tmp/kf-residency device 16 100 | grep -Fx 'pass=100 verified'
echo "PASS $1"
