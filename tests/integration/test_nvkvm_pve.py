# ABOUTME: Check the nvkvm-pve install tool's pure parts: release checksums, VM args cleanup and driver parsing.
# ABOUTME: The host steps run on a throwaway Proxmox VE host; see docs/howto/proxmox.md.
import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOL = runpy.run_path(str(ROOT / "packaging/nvkvm-pve"))
POOL = runpy.run_path(str(ROOT / "packaging/nvkvm-pve-pool.py"))
GPU = "-device virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib=4096,vram-pool=/run/nvkvm/gpu0.pool"
PVE01 = GPU + " -device nvkvm-gpu,addr=7"
HOOK = "trial:snippets/nvkvm-pve-pool.py"


class ArgsTest(unittest.TestCase):
    def test_strip_gpu_keeps_other_words_in_order(self):
        self.assertEqual(TOOL["strip_gpu"](f"-cpu host {PVE01} -smbios type=0"), "-cpu host -smbios type=0")
        self.assertEqual(TOOL["strip_gpu"](PVE01), "")
        self.assertEqual(TOOL["strip_gpu"]("-device nvkvm-gpu,addr=7"), "")

    def test_has_gpu(self):
        self.assertTrue(TOOL["has_gpu"](PVE01))
        self.assertTrue(TOOL["has_gpu"]("-device nvkvm-gpu,addr=7"))
        self.assertFalse(TOOL["has_gpu"]("-device pcie-root-port,id=r -device vfio-pci,sysfsdev=/x"))
        self.assertFalse(TOOL["has_gpu"](None))

    def test_refuses_args_it_cannot_split(self):
        with self.assertRaises(TOOL["Refusal"]):
            TOOL["strip_gpu"](f'-append "quiet splash" {PVE01}')

    def test_vm_change_removes_devices_and_only_our_hookscript(self):
        change = TOOL["gpu_vm_change"]
        self.assertEqual(change({"args": PVE01, "hookscript": HOOK}, HOOK), ["--delete", "args,hookscript"])
        self.assertEqual(change({"args": f"-cpu host {PVE01}", "hookscript": "local:snippets/other.pl"}, HOOK),
                         ["--args", "-cpu host"])
        self.assertEqual(change({"args": "-cpu host"}, HOOK), [])
        self.assertEqual(change({"hookscript": HOOK}, HOOK), ["--delete", "hookscript"])



class PackageStatusTest(unittest.TestCase):
    def test_held_and_unheld_packages_count_as_installed(self):
        # pve01 holds pve-qemu-kvm; dpkg then reports "hold ok installed".
        self.assertEqual(TOOL["parse_status"]("install ok installed 11.1.3-4"), "11.1.3-4")
        self.assertEqual(TOOL["parse_status"]("hold ok installed 11.1.3-4+nvkvm3"), "11.1.3-4+nvkvm3")

    def test_removed_or_broken_packages_do_not(self):
        for out in ("deinstall ok config-files 1.0-7", "install ok half-configured 1.0", "", None):
            with self.subTest(out=out):
                self.assertIsNone(TOOL["parse_status"](out))


class ReplaceableQemuTest(unittest.TestCase):
    STOCK = "11.1.3-4"
    OURS = "11.1.3-4+nvkvm4"

    def test_stock_same_and_earlier_nvkvm_builds_can_be_replaced(self):
        for current in (self.STOCK, self.OURS, "11.1.3-4+nvkvm3"):
            with self.subTest(current=current):
                self.assertTrue(TOOL["can_replace_qemu"](current, self.STOCK, self.OURS))

    def test_other_versions_are_refused(self):
        for current in ("11.1.3-4+nvkvm5", "11.1.3-3", "11.1.3-3+nvkvm3", "11.1.3-5", "11.1.3-4+nvkvm3~x", None):
            with self.subTest(current=current):
                self.assertFalse(TOOL["can_replace_qemu"](current, self.STOCK, self.OURS))


class DriverTest(unittest.TestCase):
    SAMPLES = [
        ("NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  595.91.07  Release Build  (root@pve01)\n",
         "595.91.07"),
        ("NVRM version: NVIDIA UNIX x86_64 Kernel Module  580.95.05  Tue Sep 30 2025\n", "580.95.05"),
    ]

    def test_tool_and_pool_helper_read_the_same_version(self):
        for text, version in self.SAMPLES:
            self.assertEqual(TOOL["driver_version"](text), version)
            self.assertEqual(POOL["driver_version"](text), version)

    def test_tool_and_pool_helper_support_the_same_driver(self):
        self.assertEqual(TOOL["SUPPORTED_DRIVER"], POOL["SUPPORTED_DRIVER"])

    def test_no_driver(self):
        self.assertIsNone(TOOL["driver_version"](""))


class BundleTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = Path(work.name)
        lines = []
        for name in ("candidate/pve-qemu-kvm_11.1.3-4+nvkvm3_amd64.deb", "candidate/nvkvm-pve-pool_1.0_all.deb",
                     "rollback/pve-qemu-kvm_11.1.3-4_amd64.deb"):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(name.encode())
            lines.append(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}")
        (self.dir / "SHA256SUMS").write_text("\n".join(lines) + "\n")

    def test_verified_release(self):
        found = TOOL["verify_bundle"](self.dir)
        self.assertEqual(len(found["candidate"]), 2)
        self.assertEqual(found["rollback"][0].name, "pve-qemu-kvm_11.1.3-4_amd64.deb")

    def test_changed_package_is_refused(self):
        (self.dir / "candidate/nvkvm-pve-pool_1.0_all.deb").write_bytes(b"changed")
        with self.assertRaisesRegex(TOOL["Refusal"], "does not match"):
            TOOL["verify_bundle"](self.dir)

    def test_paths_outside_the_release_are_refused(self):
        digest = "0" * 64
        for line in (f"{digest}  ../etc/passwd", f"{digest}  notes.txt", f"{digest} candidate/x.deb"):
            with self.subTest(line=line), self.assertRaises(TOOL["Refusal"]):
                TOOL["parse_sums"](line + "\n")


if __name__ == "__main__":
    unittest.main()
