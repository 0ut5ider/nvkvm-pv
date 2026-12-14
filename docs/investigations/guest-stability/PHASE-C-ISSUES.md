# Phase C issue tracker (found during Phase B.5)

## 1. nvkvm PCI driver name collides with the proprietary nvidia driver

- nvkvm registers a PCI driver named "nvidia" (src/guest/nvkvm_drm.c:
  .name = "nvidia"). The guest driver package installs dkms nvidia.ko,
  which registers the same name and is auto-loaded by udev.
- Consequences observed: pci_register_driver aborts
  ("Error: Driver 'nvidia' is already registered"), /proc/driver/nvidia
  procfs collisions, and a degraded two-driver state during rmmod/insmod
  churn. A hypothesis remains open that this state produced a
  poisoned-kernel oops during rmmod (see 2026-12-13.md, trace preserved).
- Candidates for Phase C: rename nvkvm's PCI driver to "nvkvm-gpu", or
  have nvkvm's guest install own a modprobe blacklist for
  nvidia/nvidia_uvm/nvidia_modeset/nvidia_peermem and verify it in
  initramfs too. Current mitigation is a test-harness blacklist written
  by the prep scripts; that does not ship with the guest image.
- Do not confuse with the "nvidia-drm" drm driver name, which is a
  separate namespace and also matches the vendor's.

## 2. module_cycle_test.sh slab check measures /proc/meminfo Slab totals

Total-based slab checks count per-cpu partial slabs (fragmentation) and
transient udev churn. Per-cache ACTIVE-object diffs (see 2026-12-13.md)
attribute growth precisely. Worth folding into the contract test.
