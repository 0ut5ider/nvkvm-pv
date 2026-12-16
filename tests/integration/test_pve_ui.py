# ABOUTME: Check that the GPU panel script is added to and removed from the Proxmox page template.
# ABOUTME: Uses the script tags from the pve-manager 9.3.1 template on pve01.
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[2] / "packaging/nvkvm-pve-ui.py"
TEMPLATE = """    <script type="text/javascript" src="/proxmoxlib.js?ver=[% wtversion %]"></script>
    <script type="text/javascript" src="/pve2/js/pvemanagerlib.js?ver=[% version %]-[% manager_mtime %]"></script>
    <script type="text/javascript" src="/pve2/ext6/locale/locale-[% lang %].js?ver=7.0.0"></script>
"""


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "index.html.tpl"
        self.path.write_text(TEMPLATE)
        self.path.chmod(0o644)

    def tearDown(self):
        self.dir.cleanup()

    def run_helper(self, *args):
        return subprocess.run([sys.executable, str(HELPER), *args], capture_output=True, text=True,
                              env=dict(os.environ, NVKVM_PVE_TEMPLATE=str(self.path)))

    def test_apply_adds_one_line_after_the_manager_script(self):
        self.assertEqual(self.run_helper("--apply", "1.0-1").returncode, 0)
        lines = self.path.read_text().splitlines()
        self.assertIn("pvemanagerlib.js", lines[1])
        self.assertEqual(lines[2], '    <script type="text/javascript" src="/pve2/js/nvkvm-pve-ui.js'
                                   '?ver=1.0-1"></script> <!-- nvkvm-pve-ui -->')
        self.assertEqual(len(lines), 4)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o644)

    def test_apply_twice_and_upgrade_keep_one_line(self):
        self.run_helper("--apply", "1.0-1")
        self.run_helper("--apply", "1.0-1")
        self.run_helper("--apply", "1.0-2")
        text = self.path.read_text()
        self.assertEqual(text.count("nvkvm-pve-ui.js"), 1)
        self.assertIn("?ver=1.0-2", text)

    def test_revert_restores_the_template(self):
        self.run_helper("--apply", "1.0-1")
        self.assertEqual(self.run_helper("--revert").returncode, 0)
        self.assertEqual(self.path.read_text(), TEMPLATE)

    def test_missing_anchor_leaves_the_template_alone(self):
        changed = TEMPLATE.replace("pvemanagerlib.js", "pvemanager.js")
        self.path.write_text(changed)
        result = self.run_helper("--apply", "1.0-1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("found 0", result.stderr)
        self.assertEqual(self.path.read_text(), changed)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ["index.html.tpl"])

    def test_rejects_unknown_arguments(self):
        self.assertNotEqual(self.run_helper("--apply").returncode, 0)
        self.assertEqual(self.path.read_text(), TEMPLATE)


if __name__ == "__main__":
    unittest.main()
