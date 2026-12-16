#!/usr/bin/python3
# ABOUTME: Add or remove the nvkvm lines in two pve-manager files: the web UI page template and the node API.
# ABOUTME: The package trigger runs it again after every pve-manager upgrade replaces those files.
import os
import re
from pathlib import Path
import sys
import tempfile

TEMPLATE = Path("/usr/share/pve-manager/index.html.tpl")
NODES = Path("/usr/share/perl5/PVE/API2/Nodes.pm")
MARKER = "nvkvm-pve-ui"


OWNED = (
    re.compile(r'^    <script type="text/javascript" src="/pve2/js/nvkvm-pve-ui\.js\?ver=[0-9A-Za-z.+~-]+"></script> '
               r'<!-- nvkvm-pve-ui -->$'),
    re.compile(r'^eval \{ require PVE::API2::Nvkvm; .* # nvkvm-pve-ui$'),
)


def without_lines(text):
    """Removes only the lines this package writes."""
    return "".join(line for line in text.splitlines(keepends=True)
                   if not any(owned.match(line.rstrip("\n")) for owned in OWNED))


def insert_after(text, anchor, closing, line, name):
    """Inserts line after the first line that starts with closing, at or after the one anchor line."""
    lines = without_lines(text).splitlines(keepends=True)
    anchors = [i for i, current in enumerate(lines) if anchor in current]
    if len(anchors) != 1:
        raise SystemExit(f"Expected one {anchor!r} in {name}, found {len(anchors)}. "
                         "The nvkvm GPU panel is not installed.")
    for i in range(anchors[0], min(anchors[0] + 4, len(lines))):
        if lines[i].lstrip().startswith(closing):
            lines.insert(i + 1, line)
            return "".join(lines)
    raise SystemExit(f"Expected {closing!r} after {anchor!r} in {name}. The nvkvm GPU panel is not installed.")


def with_panel(text, version):
    line = (f'    <script type="text/javascript" src="/pve2/js/nvkvm-pve-ui.js?ver={version}">'
            f"</script> <!-- {MARKER} -->\n")
    anchor = 'src="/pve2/js/pvemanagerlib.js'
    # The tag goes after a complete one-line script element, never inside a tag that continues.
    matches = [current for current in text.splitlines() if anchor in current]
    if len(matches) == 1 and not matches[0].rstrip().endswith("</script>"):
        raise SystemExit("The pvemanagerlib.js script tag spans several lines. The nvkvm GPU panel is not installed.")
    return insert_after(text, anchor, "<script", line, "the page template")


def with_api(text):
    # A missing or broken module must never stop the Proxmox API from loading.
    line = ('eval { require PVE::API2::Nvkvm; __PACKAGE__->register_method({ subclass => "PVE::API2::Nvkvm", '
            f"path => 'nvkvm' }}); 1 }} or warn \"{MARKER}: $@\"; # {MARKER}\n")
    return insert_after(text, 'subclass => "PVE::API2::Qemu",', "});", line, "Nodes.pm")


def replace(path, text):
    if path.read_text() == text:
        return
    info = path.stat()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{MARKER}.")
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
    nodes = Path(os.environ.get("NVKVM_PVE_NODES", NODES))
    if len(sys.argv) == 3 and sys.argv[1] == "--apply":
        # Compute both edits before writing either, so a failed anchor changes nothing.
        page = with_panel(template.read_text(), sys.argv[2])
        api = with_api(nodes.read_text())
        replace(nodes, api)
        replace(template, page)
    elif sys.argv[1:] == ["--revert"]:
        replace(template, without_lines(template.read_text()))
        replace(nodes, without_lines(nodes.read_text()))
    else:
        raise SystemExit("Expected --apply VERSION or --revert")
