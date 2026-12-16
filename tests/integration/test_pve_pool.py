# ABOUTME: Check the Proxmox pool helper: guest checks, pool size, held memory and the boot pool.
# ABOUTME: Exercise real files and real OFD locks without accessing a running guest pool.
import contextlib
import fcntl
import io
import os
from pathlib import Path
import runpy
import struct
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
            check(["-device", self.device + "/dev/shm/nv-stable/pool"], 9216)

    def test_accepts_the_staged_pool(self):
        check = runpy.run_path(str(HELPER))["check_guest_args"]
        self.assertEqual(check(["-device", self.device + "/run/nvkvm/gpu0.pool",
                                "-device", "nvkvm-gpu,addr=7", "-virtfs", "local,path=/mnt/share"], 9216), 2048)

    def test_rejects_ambiguous_or_unbudgeted_devices(self):
        check = runpy.run_path(str(HELPER))["check_guest_args"]
        gpu = self.device + "/run/nvkvm/gpu0.pool"
        for args in ([], ["-device", gpu, "-device", gpu],
                     ["-device", gpu + ",vram-pool=/tmp/other"],
                     ["-device", gpu + ",vram-mib=4096"],
                     ["-device", gpu.replace("vram-mib=2048,", "")],
                     ["-device", gpu, "-set", "device.nvkvm0.vram-pool=/tmp/other"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                check(args, 9216)

    def test_decimal_mib_must_fit_the_pool(self):
        check = runpy.run_path(str(HELPER))["check_guest_args"]
        for mib in ("0", "9217", "-1", "04096", "2G", "1.5"):
            with self.subTest(mib=mib), self.assertRaises(SystemExit):
                check(["-device", self.device.replace("2048", mib) + "/run/nvkvm/gpu0.pool"], 9216)
        # The limit follows the pool on the host, not a fixed card size.
        gpu = ["-device", self.device.replace("2048", "20000") + "/run/nvkvm/gpu0.pool"]
        self.assertEqual(check(gpu, 23552), 20000)
        with self.assertRaises(SystemExit):
            check(gpu, 9216)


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
        self.helper = runpy.run_path(str(HELPER))

    def test_boot_pool_has_the_requested_size(self):
        self.helper["prepare_pool"](self.pool, 9216)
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
        with self.assertRaises(SystemExit):
            self.helper["prepare_pool"](self.pool, 9216)
        self.assertEqual(self.pool.stat().st_mode & 0o777, 0o666)

    def test_existing_pool_of_another_size_is_never_resized(self):
        self.pool.write_bytes(bytes(12288))
        self.pool.chmod(0o600)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.helper["prepare_pool"](self.pool, 9216)
        self.assertEqual(self.pool.stat().st_size, 12288)
        self.assertEqual(out.getvalue(), "The GPU pool stays at 12288 MiB until the next boot (9216 MiB configured).\n")

    def test_restart_keeps_the_locked_inode_and_contents(self):
        self.helper["prepare_pool"](self.pool, 9216)
        with self.pool.open("r+b") as live:
            fcntl.lockf(live, fcntl.LOCK_EX | fcntl.LOCK_NB, 4096)
            live.write(b"held")
            live.flush()
            self.helper["prepare_pool"](self.pool, 9216)
            self.assertTrue(os.path.samefile(live.fileno(), self.pool))
            self.assertEqual(self.pool.read_bytes()[:4], b"held")


def ofd_lock(stream, start, length):
    # struct flock on x86_64: l_type, l_whence, l_start, l_len, l_pid.
    request = struct.pack("hhqqi4x", fcntl.F_WRLCK, os.SEEK_SET, start, length, 0)
    fcntl.fcntl(stream, fcntl.F_OFD_SETLK, request)


class HeldMemoryTest(unittest.TestCase):
    """The same OFD byte-range leases QEMU takes in src/qemu/nvkvm_vram.h."""

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.pool = Path(work.name) / "gpu0.pool"
        self.helper = runpy.run_path(str(HELPER))
        self.helper["prepare_pool"](self.pool, 9216)

    def held(self):
        return self.helper["held_mib"](self.pool, Path("/proc/locks").read_text())

    def test_free_pool_holds_nothing(self):
        self.assertEqual(self.held(), 0)

    def test_counts_each_running_vm_lease(self):
        streams = [self.pool.open("r+b") for _ in range(3)]
        for stream in streams:
            self.addCleanup(stream.close)
        ofd_lock(streams[0], 0, 4096)
        ofd_lock(streams[1], 4096, 3072)
        self.assertEqual(self.held(), 7168)
        # A lease can span holes left by VMs that stopped out of order.
        ofd_lock(streams[2], 7168, 1024)
        ofd_lock(streams[2], 9000, 216)
        self.assertEqual(self.held(), 8408)
        streams[1].close()
        self.assertEqual(self.held(), 5336)

    def test_ignores_other_files_and_waiters(self):
        other = self.pool.with_name("other.pool")
        other.write_bytes(bytes(100))
        with other.open("r+b") as stream:
            ofd_lock(stream, 0, 100)
            info = self.pool.stat()
            device = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
            waiter = f"1: -> OFDLCK ADVISORY WRITE -1 {device} 0 9215\n"
            self.assertEqual(self.helper["held_mib"](self.pool, Path("/proc/locks").read_text() + waiter), 0)

    def test_vm_that_does_not_fit_is_refused(self):
        fits = self.helper["check_fits"]
        fits("999047", 2048, 9216, 7168)
        with self.assertRaisesRegex(SystemExit, "needs 2049 MiB of GPU memory, but only 2048 of 9216 MiB are free"):
            fits("999047", 2049, 9216, 7168)


class PoolSettingsTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.config = Path(work.name) / "nvkvm" / "pve.conf"
        self.helper = runpy.run_path(str(HELPER))

    def test_default_reserve_keeps_the_pve01_pool(self):
        self.assertEqual(self.helper["read_reserve"](self.config), 1024)
        self.assertEqual(self.helper["pool_size"](10240, 1024), 9216)

    def test_reserve_round_trip(self):
        self.helper["write_reserve"](self.config, "2048", 24576)
        self.assertEqual(self.helper["read_reserve"](self.config), 2048)
        self.assertEqual(self.helper["pool_size"](24576, 2048), 22528)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o644)

    def test_rejects_a_reserve_that_leaves_no_pool(self):
        for reserve in ("10240", "-1", "1.5", "01024", ""):
            with self.subTest(reserve=reserve), self.assertRaises(SystemExit):
                self.helper["write_reserve"](self.config, reserve, 10240)
        self.assertFalse(self.config.exists())
        with self.assertRaises(SystemExit):
            self.helper["pool_size"](10240, 10240)

    def test_rejects_a_hand_edited_reserve(self):
        self.config.parent.mkdir()
        self.config.write_text("host_reserve_mib=1G\n")
        with self.assertRaisesRegex(SystemExit, "host_reserve_mib .* is not valid"):
            self.helper["read_reserve"](self.config)

    def test_status_reports_the_pool_without_a_gpu(self):
        pool = self.config.parent.parent / "gpu0.pool"
        self.helper["prepare_pool"](pool, 9216)
        report = self.helper["status"](pool, self.config, "")
        self.assertEqual((report["pool_mib"], report["held_mib"], report["free_mib"]), (9216, 0, 9216))
        self.assertEqual(report["host_reserve_mib"], 1024)

    def test_status_reports_a_bad_reserve_with_the_live_pool(self):
        pool = self.config.parent.parent / "gpu0.pool"
        self.helper["prepare_pool"](pool, 9216)
        self.config.parent.mkdir()
        self.config.write_text("host_reserve_mib=1G\n")
        report = self.helper["status"](pool, self.config, "")
        self.assertIn("is not valid", report["reserve_error"])
        self.assertIsNone(report["host_reserve_mib"])
        self.assertEqual(report["pool_mib"], 9216)

    def test_status_reports_a_missing_pool(self):
        report = self.helper["status"](self.config.parent / "gpu0.pool", self.config, "")
        self.assertIn("Missing GPU pool", report["pool_error"])
        self.assertIsNone(report["free_mib"])



class HookscriptAndDriverTest(unittest.TestCase):
    PROC = ("NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  595.91.07  Release Build  "
            "(root@pve01)  Sat Dec  5 10:48:58 AM EST 2026\nGCC version:  gcc version 14.2.0\n")

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = Path(work.name)
        self.config = self.dir / "nvkvm" / "pve.conf"
        self.helper_file = self.dir / "libexec" / "nvkvm-pve-pool.py"
        self.helper_file.parent.mkdir()
        self.helper_file.write_text("#!/bin/sh\n")
        self.helper_file.chmod(0o755)
        self.helper = runpy.run_path(str(HELPER))

    def test_settings_keep_each_other(self):
        self.helper["write_reserve"](self.config, "2048", 10240)
        self.helper["write_setting"](self.config, "hookscript", "trial:snippets/nvkvm-pve-pool.py")
        self.helper["write_reserve"](self.config, "1024", 10240)
        self.assertEqual(self.helper["read_setting"](self.config, "hookscript"), "trial:snippets/nvkvm-pve-pool.py")
        self.assertEqual(self.helper["read_reserve"](self.config), 1024)
        self.assertEqual(self.config.read_text().count("host_reserve_mib="), 1)

    def test_default_hookscript_is_on_local_storage(self):
        self.assertEqual(self.helper["read_setting"](self.config, "hookscript"), "local:snippets/nvkvm-pve-pool.py")

    def test_hookscript_must_be_a_snippet_volume(self):
        for volid in ("local:iso/x.py", "/usr/libexec/nvkvm-pve-pool.py", "local:snippets/../x", "local:snippets/a b"):
            with self.subTest(volid=volid), self.assertRaises(SystemExit):
                self.helper["write_setting"](self.config, "hookscript", volid)
        self.assertFalse(self.config.exists())

    def test_install_links_the_snippet_to_the_helper_once(self):
        snippet = self.dir / "storage" / "snippets" / "nvkvm-pve-pool.py"
        install = self.helper["install_hookscript"]
        install("local:snippets/nvkvm-pve-pool.py", snippet, self.helper_file)
        self.assertEqual(os.readlink(snippet), str(self.helper_file))
        install("local:snippets/nvkvm-pve-pool.py", snippet, self.helper_file)
        self.helper["check_hookscript"]("local:snippets/nvkvm-pve-pool.py", snippet, self.helper_file)

    def test_install_never_replaces_another_file(self):
        snippet = self.dir / "snippets" / "nvkvm-pve-pool.py"
        snippet.parent.mkdir()
        snippet.write_text("old copy\n")
        with self.assertRaisesRegex(SystemExit, "is not a link to"):
            self.helper["install_hookscript"]("local:snippets/nvkvm-pve-pool.py", snippet, self.helper_file)
        self.assertEqual(snippet.read_text(), "old copy\n")

    def test_missing_hookscript_says_how_to_install_it(self):
        with self.assertRaisesRegex(SystemExit, "--install-hookscript"):
            self.helper["check_hookscript"]("local:snippets/nvkvm-pve-pool.py", self.dir / "none", self.helper_file)

    def test_driver_version_from_open_and_proprietary_modules(self):
        version = self.helper["driver_version"]
        self.assertEqual(version(self.PROC), "595.91.07")
        self.assertEqual(version("NVRM version: NVIDIA UNIX x86_64 Kernel Module  580.95.05  Tue Sep 30 2025\n"),
                         "580.95.05")
        with self.assertRaises(SystemExit):
            version("")

    def test_only_the_driver_qemu_supports_can_start_gpu_vms(self):
        self.helper["check_driver"]("595.91.07")
        with self.assertRaisesRegex(SystemExit, "driver 610.10 is not supported .* needs 595.91.07"):
            self.helper["check_driver"]("610.10")

    def test_status_reports_hookscript_and_driver_problems(self):
        pool = self.dir / "gpu0.pool"
        self.helper["prepare_pool"](pool, 9216)
        snippet = self.dir / "snippets" / "nvkvm-pve-pool.py"
        report = self.helper["status"](pool, self.config, "", resolve=lambda volid: snippet,
                                       proc_version=lambda: self.PROC.replace("595.91.07", "610.10"))
        self.assertEqual(report["hookscript"], "local:snippets/nvkvm-pve-pool.py")
        self.assertIn("does not exist", report["hookscript_error"])
        self.assertIn("610.10 is not supported", report["driver_error"])
        self.assertEqual(report["supported_driver"], "595.91.07")
        self.assertEqual(report["pool_mib"], 9216)


if __name__ == "__main__":
    unittest.main()
