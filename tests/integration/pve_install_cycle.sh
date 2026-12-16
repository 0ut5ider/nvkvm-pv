#!/bin/bash
# ABOUTME: Run nvkvm-pve check, install and uninstall on a throwaway Proxmox VE host and verify each step.
# ABOUTME: Usage: pve_install_cycle.sh RELEASE_DIR on that host as root. Never run it on a host with real GPU VMs.
set -euo pipefail
[[ $# == 1 && -x $1/nvkvm-pve ]] || { echo "usage: $0 RELEASE_DIR" >&2; exit 2; }
[[ $(hostname) == nvkvm-pve-test ]] || { echo "refusing: only for the throwaway host nvkvm-pve-test" >&2; exit 2; }
rel=$(cd "$1" && pwd)
tool="$rel/nvkvm-pve"
step() { echo; echo "== $*"; }
fail() { echo "FAIL: $*"; exit 1; }
gpu="-device virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib=2048,vram-pool=/run/nvkvm/gpu0.pool -device nvkvm-gpu,addr=7"
stock=$(dpkg-deb -f "$rel"/rollback/pve-qemu-kvm_*.deb Version)
[[ $(dpkg-query -W -f='${Version}' pve-qemu-kvm) == "$stock" ]] || fail "start from stock QEMU $stock"
for id in 9101 9102; do qm status "$id" >/dev/null 2>&1 && fail "VM $id exists already"; done
before=$(mktemp -d)
cp /usr/share/pve-manager/index.html.tpl /usr/share/perl5/PVE/API2/Nodes.pm "$before/"

step "check refuses without the NVIDIA driver"
if "$tool" check; then fail "check passed without a driver"; fi
"$tool" check --skip-driver-check

step "install"
"$tool" install --skip-driver-check
[[ $(dpkg-query -W -f='${Version}' pve-qemu-kvm) == *+nvkvm* ]] || fail "nvkvm QEMU not installed"
apt-mark showhold | grep -qx pve-qemu-kvm || fail "pve-qemu-kvm not held"
systemctl is-enabled nvkvm-pve-pool.service | grep -qx enabled || fail "pool service not enabled"
[[ $(readlink "$(pvesm path local:snippets/nvkvm-pve-pool.py)") == /usr/libexec/nvkvm-pve-pool.py ]] || fail "hookscript link"
grep -q '# nvkvm-pve-ui$' /usr/share/perl5/PVE/API2/Nodes.pm || fail "Nodes.pm not patched"
grep -q 'nvkvm-pve-ui.js' /usr/share/pve-manager/index.html.tpl || fail "template not patched"
systemctl is-active pvedaemon pveproxy
pvesh get "/nodes/$(hostname)/nvkvm" --output-format json | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r); assert r["hookscript"]=="local:snippets/nvkvm-pve-pool.py" and "hookscript_error" not in r and "driver_error" in r'
[[ $(curl -sk https://localhost:8006/ | grep -c nvkvm-pve-ui.js) == 1 ]] || fail "web page does not load the panel"

step "install again changes nothing"
"$tool" install --skip-driver-check >/dev/null
[[ $(grep -c '# nvkvm-pve-ui$' /usr/share/perl5/PVE/API2/Nodes.pm) == 1 ]] || fail "Nodes.pm patched twice"

step "two stopped VMs with GPU settings"
qm create 9101 --name gpu-only --machine q35 --memory 512 --args "$gpu" --hookscript local:snippets/nvkvm-pve-pool.py
qm create 9102 --name gpu-mixed --machine q35 --memory 512 --args "-smbios type=0,vendor=test $gpu"

step "uninstall refuses while VMs use nvkvm"
if "$tool" uninstall; then fail "uninstall did not refuse"; fi

step "uninstall --remove-vm-gpu"
"$tool" uninstall --remove-vm-gpu
[[ $(dpkg-query -W -f='${Version}' pve-qemu-kvm) == "$stock" ]] || fail "stock QEMU not back"
if apt-mark showhold | grep -qx pve-qemu-kvm; then fail "hold left"; fi
for p in nvkvm-pve-pool nvkvm-pve-ui; do
    if dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q installed; then fail "$p still installed"; fi
done
[[ -z $(qm config 9101 | grep -E '^(args|hookscript):' || true) ]] || fail "9101 still has nvkvm settings"
[[ $(qm config 9102 | sed -n 's/^args: //p') == "-smbios type=0,vendor=test" ]] || fail "9102 args not kept"
[[ ! -e /etc/nvkvm/pve.conf ]] || fail "config left"
[[ ! -e "$(pvesm path local:snippets/nvkvm-pve-pool.py)" && ! -L "$(pvesm path local:snippets/nvkvm-pve-pool.py)" ]] || fail "hookscript link left"
cmp "$before/index.html.tpl" /usr/share/pve-manager/index.html.tpl || fail "template not restored"
cmp "$before/Nodes.pm" /usr/share/perl5/PVE/API2/Nodes.pm || fail "Nodes.pm not restored"
systemctl is-active pvedaemon pveproxy
[[ $(curl -sk https://localhost:8006/ | grep -c nvkvm-pve-ui.js) == 0 ]] || fail "web page still loads the panel"

step "remove the two test VMs"
qm destroy 9101 --purge
qm destroy 9102 --purge
echo; echo PASS
