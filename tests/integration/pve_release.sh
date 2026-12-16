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
cmp "$repo/packaging/nvkvm-pve" "$work/one/nvkvm-pve"
[[ -x "$work/one/nvkvm-pve" ]]
# The tool checks the release it ships in and refuses on a build host.
(cd "$work/one" && python3 -c 'import runpy; m = runpy.run_path("nvkvm-pve"); from pathlib import Path; r = m["verify_bundle"](Path(".")); assert len(r["candidate"]) == 3 and len(r["rollback"]) == 1, r')
if "$work/one/nvkvm-pve" install --dry-run; then exit 1; fi
pkg="$work/one/candidate/nvkvm-pve-pool_1.0-11_all.deb"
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
# The build host has no GPU and no pool; the packaged helper still reports both as errors.
"$helper" --status | python3 -c 'import json,sys; r=json.load(sys.stdin); assert r["host_reserve_mib"]==1024 and "pool_error" in r and "gpu_error" in r'
ui="$work/one/candidate/nvkvm-pve-ui_1.1-6_all.deb"
[[ $(dpkg-deb -f "$ui" Depends) == 'python3, pve-manager, nvkvm-pve-pool (= 1.0-11)' ]]
dpkg-deb -x "$ui" "$work/ui"
dpkg-deb -e "$ui" "$work/ui-control"
cmp "$repo/packaging/nvkvm-pve-ui.py" "$work/ui/usr/libexec/nvkvm-pve-ui.py"
cmp "$repo/packaging/nvkvm-pve-ui.js" "$work/ui/usr/share/pve-manager/js/nvkvm-pve-ui.js"
cmp "$repo/packaging/Nvkvm.pm" "$work/ui/usr/share/perl5/PVE/API2/Nvkvm.pm"
# Both API methods must run on the node named in the URL.
[[ $(grep -c "proxyto => 'node'" "$work/ui/usr/share/perl5/PVE/API2/Nvkvm.pm") == 2 ]]
cmp "$repo/packaging/nvkvm-pve-ui.postinst" "$work/ui-control/postinst"
cmp "$repo/packaging/nvkvm-pve-ui.prerm" "$work/ui-control/prerm"
grep -Fx 'interest-noawait /usr/share/pve-manager' "$work/ui-control/triggers"
grep -Fx 'interest-noawait /usr/share/perl5/PVE/API2/Nodes.pm' "$work/ui-control/triggers"
[[ $(stat -c %a "$work/ui-control/postinst") == 755 ]]
# The panel and the pool hook must agree on the pool path and the largest pool.
grep -Fx 'MAX_POOL_MIB = 1048576' "$helper"
grep -F 'const MAX_POOL_MIB = 1048576;' "$work/ui/usr/share/pve-manager/js/nvkvm-pve-ui.js"
grep -F 'POOL = Path("/run/nvkvm/gpu0.pool")' "$helper"
grep -F "const POOL = '/run/nvkvm/gpu0.pool';" "$work/ui/usr/share/pve-manager/js/nvkvm-pve-ui.js"
build "$work/two"
diff -r "$work/one" "$work/two"
if build "$work/one"; then exit 1; fi
if python3 "$repo/scripts/stage_pve_release.py" --patched stock.deb --stock trial.deb --output "$work/swapped"; then exit 1; fi
test ! -e "$work/swapped"
echo PASS
