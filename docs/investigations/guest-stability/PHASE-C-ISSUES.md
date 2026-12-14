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

## 2. Guest Vulkan ICD declines instance creation with zero device syscalls

- Four compatibility checks depend on Vulkan: `vulkan`, the FFmpeg
  vulkan filter chain, `hflip` (vulkan device init), and `inference`
  (llama-bench `-dev Vulkan0`). All four fail with
  `vkCreateInstance rc=-9 (VK_ERROR_INCOMPATIBLE_DRIVER)`.
- The Vulkan loader loads the ICD (`libGLX_nvidia.so.0`, 595.91.07), the
  ICD dlopens `libnvidia-glcore`, `libnvidia-glsi`, `libnvidia-gpucomp`,
  then `vk_icdGetInstanceProcAddr("vkCreateInstance")` returns NULL.
- `strace -f` shows the ICD never opens `/dev/nvidiactl`, `/dev/nvidia0`,
  `/dev/nvidia-modeset`, `/dev/dri/renderD128`, or `libnvidia-ml.so.1`.
  The decline happens before any driver or DRM access.
- Checked and ruled out: `libcuda.so.1` present and in `ldconfig`;
  `libnvidia-allocator.so.1` installed; loader 1.4.309 (Debian trixie);
  ICD manifest api_version 1.4.329; `/proc/driver/nvidia/version` present;
  guest module builds: release-main, 02eef6c, HEAD all fail identically;
  QEMU binaries: 2026-09-05 release binary and local rebuilds all fail on
  current overlays.
- One unreproducible pass was observed on 2026-12-13 between 20:43 and
  about 21:10 in a now-deleted overlay (standalone probe passed after a
  libglx-nvidia0 deb swap; the same probe failed in that boot before the
  swap). The overlay state that produced it was not archived.
- Next step: instrument `vk_icdNegotiateLoaderICDInterfaceVersion` and the
  ICD init path directly, or bisect ICD userland against the loader.
  Treat as a guest userspace staging problem until proven otherwise;
  known-limitations.md §Vulkan documents the same silent-decline shape
  caused by a missing staged `libcuda.so.1`.

## 3. Local QEMU rebuilds do not match the release binary behavior

- The September 2026 `nvkvm-v0.2.5` bundle ships a prebuilt
  `qemu-system-x86_64` (QEMU 11.1.1-dirty, built 2026-09-05). Rebuilding
  from repository sources in the local `nv-deb` chroot (tree
  `/var/tmp/nv-qemu`, QEMU v11.1.1 tag plus working-tree patches) produces
  binaries that differ in behavior on at least one visible axis:
  display/vulkan-related guest sessions. Device sources match the
  repository byte for byte except `nvkvm_ctrl_allowlist.h` comments.
- The dirty tree carries `ui/`, `accel/kvm/`, `hw/virtio/` patches that
  are not in the repository. The release binary was built from a tree
  that cannot be reproduced from the repository today.
- Action: commit the full QEMU-side patch set (or the vendor delta) so
  rebuilds are trustworthy, and document the build command.

## 4. Guest module reload after a killed GPU workload can wedge the guest

- Sequence: `kf-residency both` running, process killed by `timeout`,
  `rmmod nvkvm_guest`, then `insmod`. The new session handshake blocks
  forever inside `insmod`; the guest shows `soft lockup ... [insmod]`,
  an RCU stall, and later tasks spin in `idempotent_init_module`.
- Containment held: the host kernel stayed clean, the other two GPU
  guests kept working, and recovery was `kill` the QEMU process and boot
  the overlay again. Host Xid count did not change.
- Open: which host-side session state survives guest `rmmod` and blocks
  the next session. Needs a host-side teardown audit of the QEMU nvkvm
  device session close path.

## 5. Test trees drift from the repository

- `/dev/shm/nv-stable/nvkvm-v0.2.5/src` (9p, guest-visible) was a
  September release copy plus only the two changed KMS files. Guest
  modules built from it silently lacked the 02eef6c prefetch and UVM
  changes and the matching `src/abi` headers. Results built from it are
  valid only for that mixed tree, not for HEAD.
- Fix used on 2026-12-13: sync all six files changed since the release
  (`src/abi/nvgpu.h`, `src/abi/uvm.h`, guest `nvkvm_main.c`,
  `nvkvm_mmap.c`, `nvkvm_drm.c`, `nvkvm_kms.c`) before each rebuild.
- Action: give the test tree a build script that checks out HEAD and
  verifies a per-file sha256 manifest, or drop the tmpfs tree and mount
  a git archive directly.

## 6. Concurrent GPU work can interrupt guest NVENC initialization

On pve01 with 595.91.07, repeat 180-frame H.264 encodes in guest 9030
while 9038 runs CUDA readback. Candidate 90573a7 failed on starts 49
and 46 with `InitializeEncoder failed: generic error (20)`. A peer running
EGL and OpenCL also triggered the error. Standalone encoding passed 200
starts. Stock 3997287 and the display fix alone (374d47c) each passed
200 with CUDA active. Those controls cannot rule out an intermittent fault.

The instrumented build failed on start 6 without logging a heap rejection
or a migration rejection. A subsequent prefetch control logged migration
rejections. The cause remains open. Keep the separate FFmpeg timeout in
scope. Reproduce with the video option in the B.5 endurance test on
feature/b5-acceptance. Check output and kernel logs on all three guests.
The CUDA and graphics endurance test does not qualify video.

On 2026-12-14 the error also occurred with idle peers, on QEMU built
from 9d765ae. 9030 failed its suite encode and then start 1 of a loop.
9024 failed start 18 and 9030 then passed 20. Several CI jobs loaded
the 8-core host during these runs, so they do not compare with the
earlier idle result of 200 passes.

With `NVKVM_DEBUG=1`, 9030 failed on start 36. QEMU denied no client
and every forwarded ioctl of the failed process returned success. A
passing encode maps memory, then allocates a channel object. The failed
encode issued control 0x20800406 after the map, unmapped and freed
its objects. The user-mode driver stopped on a condition that no ioctl
reported. Debug log: evidence/pve01/run8/dbg9030/9030.log in the workspace.
