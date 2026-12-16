# ABOUTME: Check the Proxmox boot helper through its systemd environment.
# ABOUTME: Exercise real files without accessing a running guest pool.
import fcntl
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


HELPER = Path(__file__).resolve().parents[2] / "packaging/nvkvm-pve-pool.py"


class GuestBudgetTest(unittest.TestCase):
    device = "virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib=2048,vram-pool="

    def test_rejects_stale_trial_path(self):
        check = runpy.run_path(str(HELPER))["check_guest_args"]
        with self.assertRaisesRegex(SystemExit, "vram-pool"):
            check(["-device", self.device + "/dev/shm/nv-stable/pool"])

    def test_accepts_the_staged_pool(self):
        check = runpy.run_path(str(HELPER))["check_guest_args"]
        check(["-device", self.device + "/run/nvkvm/gpu0.pool",
               "-device", "nvkvm-gpu,addr=7", "-virtfs", "local,path=/mnt/share"])

    def test_rejects_ambiguous_or_unbudgeted_devices(self):
        check = runpy.run_path(str(HELPER))["check_guest_args"]
        gpu = self.device + "/run/nvkvm/gpu0.pool"
        for args in ([], ["-device", gpu, "-device", gpu],
                     ["-device", gpu + ",vram-pool=/tmp/other"],
                     ["-device", gpu + ",vram-mib=4096"],
                     ["-device", gpu.replace("vram-mib=2048,", "")],
                     ["-device", gpu, "-set", "device.nvkvm0.vram-pool=/tmp/other"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                check(args)

    def test_decimal_mib_must_fit_the_pool(self):
        check = runpy.run_path(str(HELPER))["check_guest_args"]
        for mib in ("0", "9217", "-1", "04096", "2G", "1.5"):
            with self.subTest(mib=mib), self.assertRaises(SystemExit):
                check(["-device", self.device.replace("2048", mib) + "/run/nvkvm/gpu0.pool"])


class ModesetTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.node = Path(work.name) / "modeset"
        self.helper = runpy.run_path(str(HELPER))

    def test_no_creation_without_driver(self):
        with self.assertRaisesRegex(SystemExit, "registered"):
            self.helper["prepare_modeset"](self.node, "195 nvidia\n")
        self.assertFalse(self.node.exists())

    def test_wrong_node_is_never_replaced(self):
        for kind in ("file", "link", "other"):
            node = self.node.with_name(kind)
            if kind == "file":
                node.touch()
            elif kind == "link":
                node.symlink_to("/dev/null")
            else:
                node = Path("/dev/null")
            before = node.lstat()
            with self.subTest(kind=kind), self.assertRaisesRegex(SystemExit, "195:254"):
                self.helper["prepare_modeset"](node, "195 nvidia-modeset\n")
            self.assertEqual(before.st_ino, node.lstat().st_ino)

    def test_check_only_never_creates_a_node(self):
        with self.assertRaisesRegex(SystemExit, "Missing"):
            self.helper["check_modeset"](self.node)
        self.assertFalse(self.node.exists())


class PoolBootTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.pool = Path(work.name) / "gpu0.pool"

    def start(self):
        return subprocess.run(
            [sys.executable, str(HELPER)],
            env={"RUNTIME_DIRECTORY": str(self.pool.parent)},
            capture_output=True, text=True, timeout=5,
        )

    def test_boot_reserves_only_nine_gib_for_guests(self):
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.pool.stat().st_size, 9216)
        self.assertEqual(self.pool.stat().st_mode & 0o777, 0o600)

    def test_hook_does_not_create_a_pool_or_block_shutdown(self):
        for phase in ("post-start", "pre-stop", "post-stop"):
            result = subprocess.run(
                [sys.executable, str(HELPER), "999042", phase],
                env={"RUNTIME_DIRECTORY": str(self.pool.parent)},
                capture_output=True, text=True, timeout=5,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(self.pool.exists())

    def test_rejects_an_existing_shared_file(self):
        self.pool.write_bytes(bytes(9216))
        self.pool.chmod(0o666)
        self.assertNotEqual(self.start().returncode, 0)
        self.assertEqual(self.pool.stat().st_mode & 0o777, 0o666)

    def test_oversized_trial_pool_is_rejected_without_resize(self):
        self.pool.write_bytes(bytes(12288))
        self.pool.chmod(0o600)
        result = self.start()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("12288", result.stderr)
        self.assertEqual(self.pool.stat().st_size, 12288)

    def test_restart_keeps_the_locked_inode_and_contents(self):
        self.assertEqual(self.start().returncode, 0)
        with self.pool.open("r+b") as live:
            fcntl.lockf(live, fcntl.LOCK_EX | fcntl.LOCK_NB, 4096)
            live.write(b"held")
            live.flush()
            result = self.start()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(os.path.samefile(live.fileno(), self.pool))
            self.assertEqual(self.pool.read_bytes()[:4], b"held")
