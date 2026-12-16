#!/bin/bash
# ABOUTME: Load the live Proxmox UI scripts plus a local nvkvm-pve-ui.js in headless Chromium and build the panels.
# ABOUTME: Usage: pve_ui_browser.sh HOST CHROME_HEADLESS_SHELL. Needs no login; prints PASS or the console errors.
set -euo pipefail
[[ $# == 2 && -x $2 ]] || { echo "usage: $0 HOST CHROME_HEADLESS_SHELL" >&2; exit 2; }
host=$1
shell=$2
repo=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
curl -skf "https://$host:8006/" -o "$work/index.html"
cp "$repo/packaging/nvkvm-pve-ui.js" "$work/"
python3 - "$work" "$host" <<'PY'
import re, sys
work, host = sys.argv[1], sys.argv[2]
page = open(f"{work}/index.html").read()
page = page.replace("<head>", f'<head><base href="https://{host}:8006/">', 1)
page, count = re.subn(r'(<script[^>]*pvemanagerlib\.js[^>]*></script>)',
                      rf'\1<script src="file://{work}/nvkvm-pve-ui.js"></script>', page)
assert count == 1, "pvemanagerlib.js script tag not found"
# Datacenter needs a logged-in session for its capabilities, so only node and VM views are built.
page = page.replace("</head>", """<script>
window.addEventListener('error', (e) => console.log('ERR window', e.message));
Ext.onReady(() => setTimeout(() => {
  for (const [cls, data, panel] of [
      ['PVE.node.Config', {id: 'node/x', type: 'node', node: 'x', text: 'x'}, 'pveNodeNvkvmGpu'],
      ['PVE.qemu.Config', {id: 'qemu/1', type: 'qemu', node: 'x', vmid: 1, name: 'x', text: 'x'}, 'pveNvkvmGpu']]) {
    try {
      const view = Ext.create(cls, {pveSelNode: {data}, renderTo: Ext.getBody()});
      view.activateCard('nvkvm-gpu');
      console.log(view.down(panel) ? 'OK ' + cls : 'ERR no panel in ' + cls);
    } catch (e) { console.log('ERR ' + cls + ' ' + (e && e.stack || e)); }
  }
  console.log('END');
}, 1500));
</script></head>""", 1)
open(f"{work}/test.html", "w").write(page)
PY
log=$(timeout 90 "$shell" --no-sandbox --ignore-certificate-errors --allow-file-access-from-files \
    --disable-web-security --enable-logging=stderr --v=0 --virtual-time-budget=8000 \
    --dump-dom "file://$work/test.html" 2>&1 >/dev/null | grep -F 'CONSOLE' || true)
echo "$log" | grep -E '"(OK|ERR|END)' | sed 's/.*CONSOLE:[0-9]*\] //'
echo "$log" | grep -q '"END' || { echo "FAIL: test did not finish"; exit 1; }
if echo "$log" | grep -q '"ERR'; then echo FAIL; exit 1; fi
[[ $(echo "$log" | grep -c '"OK ') == 2 ]] || { echo FAIL; exit 1; }
echo PASS
