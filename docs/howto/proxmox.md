# Install nvkvm on a Proxmox VE host

This page installs nvkvm on one Proxmox VE 9 host from a release
directory, and removes it again. One host, one GPU (GPU 0). It was
tested on pve01: Proxmox VE 9.3.1, RTX 3080, driver 595.91.07.
It also runs on a Ryzen 5900X host with an RTX 4090 (same versions).

A release directory holds `nvkvm-pve`, `SHA256SUMS`, `candidate/`
(the nvkvm QEMU and the two nvkvm packages) and `rollback/` (the stock
Proxmox QEMU it replaces). `scripts/stage_pve_release.py` builds it.

| Package | What it does |
| --- | --- |
| `pve-qemu-kvm` `11.1.3-4+nvkvm4` | Proxmox QEMU with the nvkvm devices. It replaces stock `11.1.3-4` for every VM on the host. |
| `nvkvm-pve-pool` | Boot service for the GPU memory pool, the VM start check, `/etc/nvkvm/pve.conf`. |
| `nvkvm-pve-ui` | "GPU (nvkvm)" panels on each node and VM in the web UI, and the API `/nodes/{node}/nvkvm`. |

## 1. Install the host driver (manual)

`nvkvm-pve` does not install drivers. Install NVIDIA 595.91.07 with
the **open** kernel module from NVIDIA's Debian 13 local repository,
for example `nvidia-kernel-open-dkms`, `nvidia-modprobe`,
`libnvidia-ml1` and `firmware-nvidia-gsp`, plus
`proxmox-headers-$(uname -r)` for DKMS. `proxmox-default-headers` can
bring a newer kernel with it. Then hold the driver packages so
an upgrade cannot change the version:

```bash
apt-mark hold nvidia-kernel-open-dkms nvidia-modprobe libnvidia-ml1 firmware-nvidia-gsp
cat /proc/driver/nvidia/version     # must show 595.91.07
```

The nvkvm QEMU accepts a GPU memory budget only on 595.91.07. On any
other driver, GPU VMs refuse to start with a message that says so.

If the card was passed through to a VM, first remove `hostpci` from every
VM that uses it. Remove its `vfio-pci ids=` option and any `nvidia`
blacklist from `/etc/modprobe.d`, run `update-initramfs -u` and reboot.
Those VMs lose the GPU. Windows guests cannot use nvkvm.

## 2. Check and install

The default hookscript volume is on `local`. Allow snippets there first.
`--content` replaces the whole list, so name the present types too:

```bash
pvesm set local --content backup,import,iso,vztmpl,snippets
```

Copy the release directory to the host and run, as root:

```bash
./nvkvm-pve check
./nvkvm-pve install                       # hookscript on local:snippets
./nvkvm-pve install --hookscript mystore:snippets/nvkvm-pve-pool.py --reserve 1024
```

`check` changes nothing. `install` refuses unless the host has
Proxmox VE 9, the stock QEMU version this release replaces (or this or
an earlier nvkvm build of it), and driver 595.91.07. It then:

1. verifies every package against `SHA256SUMS` and installs them;
2. puts `pve-qemu-kvm` on apt hold, so the web UI's Upgrade button
   cannot replace the nvkvm QEMU;
3. writes the hookscript volume and optional host reserve to
   `/etc/nvkvm/pve.conf`;
4. enables and starts `nvkvm-pve-pool.service`;
5. links the hookscript volume to `/usr/libexec/nvkvm-pve-pool.py`;
6. prints the pool status.

To update a host from an earlier nvkvm release, run `check` and `install`
from the new release directory. The host reserve stays as it is.

Running VMs keep their QEMU until a full stop and start; a reboot inside
the guest is not enough. Reload the web UI with
Ctrl+F5 and open **pve01 → GPU (nvkvm)**: "Host checks" must say the
driver is supported and the hookscript is installed.

## 3. Give a VM the GPU

Open the VM's **GPU (nvkvm)** panel, turn on **Share host GPU**, set
the GPU memory, and leave **Display device** on for a desktop (q35
machines only). The change applies at the next VM start. A VM whose
memory does not fit in the free pool does not start; budgets may add
up to more than the pool, like RAM.

Inside the VM, install the NVIDIA 595.91.07 userspace libraries and the
`nvkvm-guest-dkms` package: see
[packaging/guest/README.md](../../packaging/guest/README.md).

## 4. Remove nvkvm

```bash
./nvkvm-pve uninstall --dry-run           # prints every step
./nvkvm-pve uninstall --remove-vm-gpu
```

`uninstall` refuses while a GPU VM runs. It refuses while any VM still
has nvkvm devices, unless `--remove-vm-gpu` is given; that option
removes the nvkvm devices and the nvkvm hookscript from those VMs and
keeps the rest of their `args` line. It then stops and disables the
pool service, removes the hookscript link, purges both nvkvm packages,
removes the apt hold, reinstalls the stock QEMU from `rollback/`, and
removes `/etc/nvkvm/pve.conf`. The NVIDIA host driver stays.

`tests/integration/pve_install_cycle.sh` runs check, install, a second
install and `uninstall --remove-vm-gpu` on a throwaway Proxmox VE host
named `nvkvm-pve-test` and verifies each step, including that
Proxmox's files come back byte for byte. It passed twice on
2026-12-16 (Proxmox VE 9.3.1, no GPU, `--skip-driver-check`).

## Limits

- One GPU per host. Only GPU 0 is shared.
- A new Proxmox QEMU needs a new nvkvm release. Until then the hold
  keeps the host on the nvkvm QEMU, without Proxmox's QEMU updates.
- Live migration, snapshots that include RAM, and hibernation are not
  tested with the GPU on.
- The web UI panels change Proxmox's `index.html.tpl` and `Nodes.pm`
  by one line each. A dpkg trigger adds the lines again after a
  pve-manager upgrade; if Proxmox changes those files too much, the
  panels are missing until a new nvkvm release, and VMs keep working.
