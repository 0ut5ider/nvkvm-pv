# ABOUTME: Check that the nvkvm lines are added to and removed from the Proxmox page template and node API.
# ABOUTME: Uses excerpts of the pve-manager 9.3.1 files on pve01.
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
NODES = """    die "commands is not a valid array of commands: $@";
}

__PACKAGE__->register_method({
    subclass => "PVE::API2::Qemu",
    path => 'qemu',
});

__PACKAGE__->register_method({
    subclass => "PVE::API2::LXC",
    path => 'lxc',
});
"""
API_LINE = ("eval { require PVE::API2::Nvkvm; __PACKAGE__->register_method({ subclass => \"PVE::API2::Nvkvm\", "
            "path => 'nvkvm' }); 1 } or warn \"nvkvm-pve-ui: $@\"; # nvkvm-pve-ui")


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "index.html.tpl"
        self.path.write_text(TEMPLATE)
        self.path.chmod(0o644)
        self.nodes = Path(self.dir.name) / "Nodes.pm"
        self.nodes.write_text(NODES)

    def tearDown(self):
        self.dir.cleanup()

    def run_helper(self, *args):
        return subprocess.run([sys.executable, str(HELPER), *args], capture_output=True, text=True,
                              env=dict(os.environ, NVKVM_PVE_TEMPLATE=str(self.path),
                                       NVKVM_PVE_NODES=str(self.nodes)))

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
        self.assertEqual(self.nodes.read_text(), NODES)

    def test_api_registers_after_the_qemu_subclass(self):
        self.assertEqual(self.run_helper("--apply", "1.0-1").returncode, 0)
        lines = self.nodes.read_text().splitlines()
        self.assertEqual(lines[6], "});")
        self.assertEqual(lines[7], API_LINE)
        self.assertEqual(self.nodes.read_text().count("nvkvm"), API_LINE.count("nvkvm"))

    def test_api_line_keeps_the_proxmox_api_loading(self):
        module = Path(self.dir.name) / "check.pl"
        script = ("package Stub; sub register_method { die 'unexpected' }\n"
                  "package main; @main::ISA = ('Stub');\n" + API_LINE + "\nprint \"loaded\\n\";\n")
        module.write_text(script)
        result = subprocess.run(["perl", str(module)], capture_output=True, text=True)
        self.assertEqual(result.stdout, "loaded\n")
        self.assertIn("nvkvm-pve-ui: Can't locate PVE/API2/Nvkvm.pm", result.stderr)

    def test_missing_api_anchor_changes_neither_file(self):
        self.nodes.write_text(NODES.replace("PVE::API2::Qemu", "PVE::API2::Kvm"))
        result = self.run_helper("--apply", "1.0-1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Nodes.pm", result.stderr)
        self.assertEqual(self.path.read_text(), TEMPLATE)

    def test_missing_anchor_leaves_the_template_alone(self):
        changed = TEMPLATE.replace("pvemanagerlib.js", "pvemanager.js")
        self.path.write_text(changed)
        result = self.run_helper("--apply", "1.0-1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("found 0", result.stderr)
        self.assertEqual(self.path.read_text(), changed)
        self.assertEqual(self.nodes.read_text(), NODES)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ["Nodes.pm", "index.html.tpl"])

    def test_multiline_manager_script_is_refused(self):
        changed = TEMPLATE.replace('manager_mtime %]"></script>', 'manager_mtime %]"\n        defer></script>')
        self.path.write_text(changed)
        result = self.run_helper("--apply", "1.0-1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("spans several lines", result.stderr)
        self.assertEqual(self.path.read_text(), changed)
        self.assertEqual(self.nodes.read_text(), NODES)

    def test_revert_keeps_lines_that_only_mention_the_package(self):
        note = "    <!-- see nvkvm-pve-ui for the GPU panel -->\n"
        self.path.write_text(note + TEMPLATE)
        self.run_helper("--apply", "1.0-1")
        self.run_helper("--revert")
        self.assertEqual(self.path.read_text(), note + TEMPLATE)

    def test_rejects_unknown_arguments(self):
        self.assertNotEqual(self.run_helper("--apply").returncode, 0)
        self.assertEqual(self.path.read_text(), TEMPLATE)


if __name__ == "__main__":
    unittest.main()
