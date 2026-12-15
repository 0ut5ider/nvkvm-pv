# ABOUTME: Check the Proxmox boot helper through its systemd environment.
# ABOUTME: Exercise real files without accessing a running guest pool.
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HELPER = Path(__file__).resolve().parents[2] / "packaging/nvkvm-pve-pool.py"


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
