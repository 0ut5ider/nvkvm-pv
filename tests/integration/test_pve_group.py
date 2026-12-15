# ABOUTME: Test the private GPU group controls without a running Proxmox manager.
# ABOUTME: Simulate partial configuration writes and failed group starts.
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pve_group as group


class GroupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        phase = Path(tmp.name)
        self.enterContext(patch.object(group, "PHASE", phase))
        saved = phase / "transition38"
        saved.mkdir()
        self.directory = phase / "managed39"
        (self.directory / "43200").mkdir(parents=True)
        self.settings = {}
        for vmid in group.IDS:
            cfg = f"args: gpu-{vmid}{group.SHARE}\nonboot: 0\n"
            (saved / f"{vmid}.attached").write_text(cfg)
            self.settings[vmid] = cfg
        self.enterContext(patch.object(group, "current", self.settings.__getitem__))
        self.calls = []
        self.fail_at = None
        self.enterContext(patch.object(group, "private", self.private))

    def private(self, *command):
        self.calls.append(command)
        if len(self.calls) == self.fail_at:
            raise subprocess.CalledProcessError(1, command)
        if command[:2] == ("qm", "set"):
            vmid = command[2]
            fields = dict(zip(command[3::2], command[4::2]))
            args = fields.get("--args", self.settings[vmid].splitlines()[0][6:])
            self.settings[vmid] = f"args: {args}\nonboot: {fields['--onboot']}\n"

    def test_incomplete_or_failed_endurance_blocks_mutations(self):
        with patch.object(group, "manager") as manager:
            for rc, result in [(None, None), ("0", None), ("0", "FAIL"), ("1", "PASS")]:
                if rc:
                    (self.directory / "43200.done").write_text(rc)
                if result:
                    (self.directory / "43200/result.done").write_text(result)
                for stage in ("shutdown", "start", "restore"):
                    with self.assertRaisesRegex(RuntimeError, "Endurance"):
                        group.run(stage)
            manager.assert_not_called()
            self.assertFalse(self.calls)

    def test_complete(self):
        (self.directory / "43200.done").write_text("0\n")
        (self.directory / "43200/result.done").write_text("PASS\n")
        group.finished(self.directory)

    def test_group_start(self):
        group.start()
        self.assertEqual(self.calls[6], ("pvenode", "startall", "--vms", "999045,999046,999047"))
        self.assertEqual([cmd[-2:] for cmd in self.calls[3:6]],
                         [(vmid, "pre-start") for vmid in group.IDS])
        for vmid in group.IDS:
            self.assertEqual(self.settings[vmid], f"args: gpu-{vmid}\nonboot: 0\n")

    def test_failure_before_or_during_start(self):
        original = self.settings.copy()
        for index in range(1, 8):
            with self.subTest(index=index):
                self.calls.clear()
                self.fail_at = index
                with self.assertRaises(subprocess.CalledProcessError):
                    group.start()
                self.assertTrue(all("onboot: 0" in cfg for cfg in self.settings.values()))
                group.restore()
                self.assertEqual(self.settings, original)

    def test_cleanup_continues_after_one_error(self):
        self.fail_at = 8
        with self.assertRaisesRegex(RuntimeError, "autostart"):
            group.start()
        for vmid in group.IDS[1:]:
            self.assertIn("onboot: 0", self.settings[vmid])
        group.restore()
        group.check_config(True)

    def test_refuse_unrelated_changes(self):
        self.settings[group.IDS[-1]] += "cores: 8\n"
        for action in (group.start, group.restore):
            with self.assertRaises(RuntimeError):
                action()
        self.assertFalse(self.calls)
