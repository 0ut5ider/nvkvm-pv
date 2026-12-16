#!/bin/bash
# ABOUTME: Exercise the pve01 release builder without installing either package.
# ABOUTME: Verify the exact QEMU pair, companion payloads and repeatable output.
set -euo pipefail
[[ $# == 2 && $1 == --work && -d $2 ]]
repo=$(cd "$(dirname "$0")/../.." && pwd)
cd "$2"
work=$(mktemp -d "$PWD/check.XXXXXXXX")
echo "Keeping release test files in $work"
build() {
    python3 "$repo/scripts/stage_pve_release.py" --patched trial.deb --stock stock.deb --output "$1"
}
build "$work/one"
(cd "$work/one" && sha256sum -c SHA256SUMS)
cmp trial.deb "$work/one/candidate/pve-qemu-kvm_11.1.3-4+nvkvm3_amd64.deb"
cmp stock.deb "$work/one/rollback/pve-qemu-kvm_11.1.3-4_amd64.deb"
pkg="$work/one/candidate/nvkvm-pve-pool_1.0-7_all.deb"
[[ $(dpkg-deb -f "$pkg" Depends) == 'python3, kmod, nvidia-modprobe, pve-qemu-kvm (= 11.1.3-4+nvkvm3)' ]]
dpkg-deb -x "$pkg" "$work/tree"
helper="$work/tree/usr/libexec/nvkvm-pve-pool.py"
unit="$work/tree/usr/lib/systemd/system/nvkvm-pve-pool.service"
cmp "$repo/packaging/nvkvm-pve-pool.py" "$helper"
cmp "$repo/packaging/nvkvm-pve-pool.service" "$unit"
grep -Fx 'ExecStartPre=/usr/bin/nvidia-modprobe -c 0' "$unit"
grep -Fx 'ExecStartPre=/usr/bin/nvidia-modprobe -c 255' "$unit"
grep -Fx 'ExecStartPre=/usr/bin/nvidia-modprobe -u -c 0' "$unit"
if grep -F 'nvidia-modprobe -u -c 1' "$unit"; then exit 1; fi
grep -Fx 'ExecStartPre=/usr/sbin/modprobe nvidia_modeset' "$unit"
grep -Fx 'ExecStartPre=/usr/bin/python3 /usr/libexec/nvkvm-pve-pool.py --prepare-modeset' "$unit"
grep -Fx 'ExecStart=/usr/bin/python3 /usr/libexec/nvkvm-pve-pool.py' "$unit"
mkdir "$work/runtime"
RUNTIME_DIRECTORY="$work/runtime" "$helper"
[[ $(stat -c %s "$work/runtime/gpu0.pool") == 9216 ]]
ui="$work/one/candidate/nvkvm-pve-ui_1.0-1_all.deb"
[[ $(dpkg-deb -f "$ui" Depends) == 'python3, pve-manager, nvkvm-pve-pool (= 1.0-7)' ]]
dpkg-deb -x "$ui" "$work/ui"
dpkg-deb -e "$ui" "$work/ui-control"
cmp "$repo/packaging/nvkvm-pve-ui.py" "$work/ui/usr/libexec/nvkvm-pve-ui.py"
cmp "$repo/packaging/nvkvm-pve-ui.js" "$work/ui/usr/share/pve-manager/js/nvkvm-pve-ui.js"
cmp "$repo/packaging/nvkvm-pve-ui.postinst" "$work/ui-control/postinst"
cmp "$repo/packaging/nvkvm-pve-ui.prerm" "$work/ui-control/prerm"
grep -Fx 'interest-noawait /usr/share/pve-manager' "$work/ui-control/triggers"
[[ $(stat -c %a "$work/ui-control/postinst") == 755 ]]
# The panel and the pool hook must agree on the pool size and path.
grep -Fx 'BUDGET_MIB = 9216' "$helper"
grep -F 'const BUDGET_MIB = 9216;' "$work/ui/usr/share/pve-manager/js/nvkvm-pve-ui.js"
grep -F 'POOL = Path("/run/nvkvm/gpu0.pool")' "$helper"
grep -F "const POOL = '/run/nvkvm/gpu0.pool';" "$work/ui/usr/share/pve-manager/js/nvkvm-pve-ui.js"
build "$work/two"
diff -r "$work/one" "$work/two"
if build "$work/one"; then exit 1; fi
if python3 "$repo/scripts/stage_pve_release.py" --patched stock.deb --stock trial.deb --output "$work/swapped"; then exit 1; fi
test ! -e "$work/swapped"
echo PASS
