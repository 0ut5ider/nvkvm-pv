#!/usr/bin/python3
# ABOUTME: Add or remove the nvkvm GPU panel script in the Proxmox web UI page template.
# ABOUTME: The package trigger runs it again after every pve-manager upgrade replaces the template.
import os
from pathlib import Path
import sys
import tempfile

TEMPLATE = Path("/usr/share/pve-manager/index.html.tpl")
ANCHOR = 'src="/pve2/js/pvemanagerlib.js'
MARKER = "<!-- nvkvm-pve-ui -->"


def script_line(version):
    return (f'    <script type="text/javascript" src="/pve2/js/nvkvm-pve-ui.js?ver={version}">'
            f"</script> {MARKER}\n")


def without_panel(text):
    return "".join(line for line in text.splitlines(keepends=True) if MARKER not in line)


def with_panel(text, version):
    lines = without_panel(text).splitlines(keepends=True)
    anchors = [i for i, line in enumerate(lines) if ANCHOR in line]
    if len(anchors) != 1:
        raise SystemExit(f"Expected one pvemanagerlib.js script in the template, found {len(anchors)}. "
                         "The GPU panel is not installed.")
    lines.insert(anchors[0] + 1, script_line(version))
    return "".join(lines)


def replace(path, text):
    if path.read_text() == text:
        return
    info = path.stat()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".nvkvm-pve-ui.")
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
        os.chmod(tmp, info.st_mode & 0o7777)
        os.chown(tmp, info.st_uid, info.st_gid)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


if __name__ == "__main__":
    template = Path(os.environ.get("NVKVM_PVE_TEMPLATE", TEMPLATE))
    if len(sys.argv) == 3 and sys.argv[1] == "--apply":
        replace(template, with_panel(template.read_text(), sys.argv[2]))
    elif sys.argv[1:] == ["--revert"]:
        replace(template, without_panel(template.read_text()))
    else:
        raise SystemExit("Expected --apply VERSION or --revert")
