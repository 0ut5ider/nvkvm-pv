# nvkvm Proxmox UI review

Date **2026-12-16**  
Role **Independent reviewer**  
Question **Can the nvkvm Proxmox UI, API, and package lifecycle safely manage VM GPU settings and the host pool?**  
Model **gpt-6.2-sol**

Reviewed `a0e6dad..16340ac` on `feature/phase-c-desktop`. During the review, the branch advanced to `4407fde` and pve01 moved from UI 1.1-1 to 1.1-2. The findings refer to the requested commits. The later change resolves finding 1 in the inspected code. Host checks used read-only commands.

## Findings

1. **blocking** · The committed script breaks initialization of the shared Proxmox config panel. `packaging/nvkvm-pve-ui.js:3,333,470,476–492`. ExtJS 7 obtains the calling method through `this.callParent.caller`. The strict-mode methods hide that caller, including the override that runs for every `PVE.panel.Config` instance. Selecting a node or VM can therefore break the stock config navigation. Probe A ran all three committed methods with the installed ExtJS `callParent` and reproduced `TypeError: Cannot read properties of null (reading '$owner')` three times. Removing the directive in memory restored all three parent calls. Drop the directive from this script and keep a test that opens a stock VM tab, a stock node tab, and both added tabs. The concurrent `4407fde` commit removes the directive and adds a browser test. I verified the source change and the installed 1.1-2 script.

2. **blocking** · Both API methods run on the connected node regardless of the node in the URL. `packaging/Nvkvm.pm:31–49,52–77`. The methods omit `proxyto => 'node'`. Proxmox checks the `/nodes/{node}` ACL and then sends protected calls without a proxy target to the local pvedaemon. On a cluster, selecting B while connected to A therefore reads A's pool and can save the reserve on A. A user with `Sys.Modify` on B could cause the write to apply to A under B's permission check. Probe B confirmed the routing defect with GET. A nonexistent node returned the same pve01 pool as the real node, while the stock status endpoint failed to resolve the nonexistent node. Add `proxyto => 'node'` to both methods and verify behavior through a two-node cluster. The PUT consequence follows from the shared routing and handler code. No live PUT ran.

3. **blocking** · The display switch can turn a bootable SATA VM into an unbootable VM. `packaging/nvkvm-pve-ui.js:11,99–105,225`. Enabling GPU sharing on a VM defaults the display switch to on. On i440fx, Proxmox puts its first SATA controller at PCI slot `07.0`, the same slot the UI assigns to `nvkvm-gpu`. Probe C reproduced the collision with the exact QEMU binary installed on pve01. QEMU reported `PCI: slot 7 function 0 not available for nvkvm-gpu, in use by ich9-ahci,id=ahci0`. Check the effective PCI layout before saving a display-on config and report the conflicting device. Where the layout is incompatible, let the operator save GPU sharing with the display off. Verify guest graphics before changing the address convention.

4. **blocking** · A missing pool prevents the operator from removing GPU sharing through the VM panel. `packaging/nvkvm-pve-ui.js:113–131,217–243,252–255`. After a failed pool boot, the hook will refuse to start a configured GPU VM. The same missing-pool result disables Save, even if the operator turns GPU sharing off. Probe D returned `GPU enabled: true save disabled: true` while the existing config helper produced `{"delete":"args,hookscript"}` with no pool. Let a valid VM config save a disable operation when pool status is unavailable. Keep pool validation for operations that enable the GPU or set a budget.

5. **blocking** · The node panel misses a known boot capacity shortfall after a reserve change. `packaging/nvkvm-pve-ui.js:167–176,375–395`. The boot calculation uses active config for VMs that are running and compares the resulting total to the current pool. Proxmox uses pending config when it next starts those VMs, and the pool service applies the saved reserve at boot. Probe D used 9,216 MiB active budget, 9,728 MiB after a pending edit, and an 8,192 MiB next pool. It printed a 9,216 MiB boot total and the new pool size with no warning. Use next-start configs for boot budgeting and compare them to `next_pool_mib`. Keep the live usage figure tied to the actual leases. Saving an overbooked configuration can remain allowed.

6. **note** · Failure to read one unrelated VM disables the selected VM's Save action. `packaging/nvkvm-pve-ui.js:167–176,204–207,244–246,358–359`. Deleting or migrating VM 103 between the list and per-VM GET can make the entire load reject, even when editing VM 101 with a working pool. Probe D returned `Configuration file for VM 103 does not exist save disabled: true` in that case. Handle each per-VM failure and mark the aggregate incomplete. The selected VM's edit depends on its own config and the relevant pool checks. Also qualify node-wide totals when the Proxmox inventory omits VMs the user lacks `VM.Audit` on. I verified that filter in the installed `PVE/API2/Qemu.pm` source and did not exercise a restricted account.

7. **note** · Install can succeed without the hook volume the UI requires. `packaging/nvkvm-pve-ui.js:9,121–124`, `scripts/stage_pve_release.py:53–65,68–85`. The packages install the helper in `/usr/libexec`, while the UI always submits a `trial:snippets/` volume. pve01 works because its `trial` storage contains a separately provisioned symlink. Probe E confirmed both the live symlink and Proxmox's `storage 'trial' does not exist` result with a synthetic empty storage config. A fresh install or a storage rename can leave both panels available but every enable attempt rejected. Publish and surface the site prerequisite, or resolve the configured snippets volume and check it before enabling the action. Use the same volume when recognizing an existing hook.

8. **note** · The template helper can report success after a harmless upstream reformat leaves malformed HTML. Its revert also deletes any line containing the marker. `packaging/nvkvm-pve-ui.py:14–29,32–35,70–72`. If a pve-manager update puts `defer` on the next line of the stock script tag, the trigger inserts the nvkvm tag inside the unfinished opening tag. Probe F found one script start tag with two `src` attributes. The same probe showed a comment that merely mentions the package being removed by revert. Match the end of the complete stock script element, preserve its attributes, and remove only the precise lines owned by the package. Add apply, trigger, and revert checks for multiline markup. I reproduced the helper behavior with a fixture. The installed 9.3.1 template uses the supported single-line markup.

9. **note** · An invalid hand-edited reserve makes all status unavailable and prevents correction from the node panel. `packaging/nvkvm-pve-pool.py:43–56,206–220`, `packaging/nvkvm-pve-ui.js:355–360,398–410`. With `host_reserve_mib=1G`, `status()` exits before reporting the live pool. The initial load never sets `loaded`, so the reserve Save handler returns without sending a request. Probe G reproduced the missing JSON on that exact input. Return a reserve validation error alongside live pool status and let a permitted user submit a corrected integer. Keep the strict validation for boot and writes.

10. **note** · Pool readiness omits the bundled QEMU driver's exact compatibility rule. `packaging/nvkvm-pve-pool.py:88–109,206–218,223–238`, `src/qemu/virtio_nvgpu.c:1431–1444`. A driver upgrade that still exposes NVML can yield a healthy-looking pool while every budgeted guest fails at QEMU device realization. Probe H confirmed that the deployed binary pins the lease path to `595.91.07`. I did not reproduce a guest start on another driver. Expose a compatibility error in status and pre-start using the release's supported driver requirement, while preserving the option to disable GPU sharing.

## Commands and results

Run the local commands from `upstream/b5-acceptance`. In the snippets below, `pve` is shorthand for `ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ConnectTimeout=8 root@pve01.internal`.

- `git show --format=short --stat 8ad3393 3e7248e 16340ac`, `git diff a0e6dad...HEAD` on the affected release and integration files, and numbered source reads covered the stated range. `git diff --check a0e6dad..16340ac` passed.
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests/integration/test_pve_pool.py tests/integration/test_pve_ui.py` passed all 30 tests. `node --test tests/integration/test_pve_ui.js` passed all 12 tests on the original checkout. `sh -n` on each maintainer script and `bash -n tests/integration/pve_release.sh` passed. The release build and package install, upgrade, and remove cycles were not run.
- `pve 'dpkg-query -W pve-manager nvkvm-pve-ui nvkvm-pve-pool'` returned 9.3.1, 1.1-1, and 1.0-8 initially. The later UI query returned 1.1-2. `pve 'systemctl is-active nvkvm-pve-pool.service'` returned `active`. `diff -u` between the original and installed `Nodes.pm` showed just the guarded registration. The live template had one extension script tag. `pvesh ls /nodes/pve01` listed the stock endpoints and omitted `nvkvm`, although the direct GET worked. The host lacked `rg`, so source checks used `grep`.

### A. ExtJS parent dispatch

```sh
node <<'JS'
const { execFileSync } = require('node:child_process');
const { runInNewContext } = require('node:vm');
const source = execFileSync('git', ['show', '16340ac:packaging/nvkvm-pve-ui.js'], { encoding: 'utf8' });
const extSource = execFileSync('ssh', ['-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'UpdateHostKeys=no', '-o', 'ConnectTimeout=8', 'root@pve01.internal', "sed -n '13625,13649p' /usr/share/javascript/extjs/ext-all-debug.js"], { encoding: 'utf8' });
const callParent = Function('noArgs', 'return ({' + extSource + '}).callParent')([]);
for (const script of [source, source.replace("'use strict';", '')]) {
    const context = {
        Ext: {
            define: (name, config) => {
                const init = config.initComponent;
                init.$previous = () => 'parent reached';
                const instance = {
                    items: [], pveSelNode: { data: {} }, isXType: () => false,
                    callParent, on: () => {},
                };
                try { init.call(instance); console.log(name || 'PVE.panel.Config override', 'parent reached'); }
                catch (error) { console.log(name || 'PVE.panel.Config override', error.toString()); }
            },
            create: () => ({}),
        },
        gettext: (text) => text,
        Proxmox: { Utils: {} },
    };
    console.log(script === source ? 'committed' : 'strict directive removed in memory');
    runInNewContext(script, context);
}
JS
```

```text
committed
PVE.qemu.NvkvmGpu TypeError: Cannot read properties of null (reading '$owner')
PVE.node.NvkvmGpu TypeError: Cannot read properties of null (reading '$owner')
PVE.panel.Config override TypeError: Cannot read properties of null (reading '$owner')
strict directive removed in memory
PVE.qemu.NvkvmGpu parent reached
PVE.node.NvkvmGpu parent reached
PVE.panel.Config override parent reached
```

`git show 16340ac:packaging/nvkvm-pve-ui.js | sha256sum` matched the installed 1.1-1 script at `5671e564ad046f7fd40f541df75753d08b9220085262fb68b5567f4017e9775e`. `git show 4407fde -- packaging/nvkvm-pve-ui.js` showed the directive removal.

### B. Node routing

```sh
pve 'for node in pve01 review-no-such-node; do pvesh get /nodes/$node/nvkvm --output-format json; done; pvesh get /nodes/review-no-such-node/status --output-format json'
```

Both nvkvm GETs returned `{"driver":"595.91.07","free_mib":0,"gpu":"NVIDIA GeForce RTX 3080","gpus":1,"held_mib":9216,"host_reserve_mib":1024,"next_pool_mib":9216,"pool_mib":9216,"total_mib":10240,"used_mib":363}`. The stock GET returned `hostname lookup 'review-no-such-node' failed`. `PVE/HTTPServer.pm:179–199` and `PVE/CLI/pvesh.pm:86–108` confirmed the routing branch. `pvesh get /nodes` showed one node.

### C. Display address collision

```sh
ulimit -c 0
rootfs=/home/outsider/Projects/kayfabe-pve01/artifacts/pve-c/debian
qemu=/home/outsider/Projects/kayfabe-pve01/artifacts/pve-c/work4/trial5/debian/pve-qemu-kvm/usr/bin/qemu-system-x86_64
loader="$rootfs/usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2"
libs="$rootfs/usr/lib:$rootfs/usr/lib/x86_64-linux-gnu:$rootfs/usr/lib/x86_64-linux-gnu/ceph:$rootfs/usr/lib/x86_64-linux-gnu/pulseaudio"
"$loader" --library-path "$libs" "$qemu" --version
timeout 5s "$loader" --library-path "$libs" "$qemu" -L "$rootfs/tmp/prefix/share/qemu" -no-user-config -nodefaults -machine pc,accel=tcg -display none -monitor none -serial none -net none -S -device ahci,id=ahci0,multifunction=on,bus=pci.0,addr=0x7 -device nvkvm-gpu,addr=7
```

```text
QEMU emulator version 11.1.3 (pve-qemu-kvm_11.1.3-4+nvkvm3)
qemu-system-x86_64: -device nvkvm-gpu,addr=7: PCI: slot 7 function 0 not available for nvkvm-gpu, in use by ich9-ahci,id=ahci0
```

`sha256sum "$qemu"` and `pve 'sha256sum /usr/bin/kvm'` both returned `2247552561a0510c38eaff9a39626e8917ec98165c16cfbdb90b4889dca1b6d0`. The stock address and device generation came from live `PVE/QemuServer/PCI.pm:170` and `PVE/QemuServer.pm:3637–3641`. Earlier direct launches with the control machine's loader hit missing shared libraries and then a segmentation fault. The matching Debian loader produced the result above.

### D. Next boot, unrelated VM error, and missing pool

```sh
node <<'JS'
const { execFileSync } = require('node:child_process');
const { runInNewContext } = require('node:vm');
const definitions = {};
const sizes = { 101: 4096, 102: 3072, 103: 2048 };
const args = (size) => `-device virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib=${size},vram-pool=/run/nvkvm/gpu0.pool`;
const pool = { pool_mib: 9216, next_pool_mib: 8192, free_mib: 0, held_mib: 9216, host_reserve_mib: 2048 };
let failConfig = false;
const context = {
    gettext: String,
    module: {},
    Ext: {
        define: (name, definition) => { definitions[name] = definition; },
        create: () => ({ setData() {} }),
        htmlEncode: String,
        String: { format: (text, ...values) => text.replace(/\{(\d+)\}/g, (_, at) => values[at]) },
    },
    Proxmox: { Utils: {}, Async: { api2: async ({ url, params }) => {
        let data = pool;
        if (url.endsWith('/qemu')) data = Object.keys(sizes).map((vmid) => ({ vmid, status: 'running' }));
        if (url.endsWith('/config')) {
            const vmid = Number(url.split('/').at(-2));
            if (failConfig && vmid === 103) throw Error('Configuration file for VM 103 does not exist');
            data = { args: args(sizes[vmid] + (vmid === 101 && !params?.current ? 512 : 0)), onboot: 1 };
        }
        return { result: { data } };
    } } },
};
runInNewContext(execFileSync('git', ['show', '16340ac:packaging/nvkvm-pve-ui.js'], { encoding: 'utf8' }), context);

async function render(name) {
    const values = {}, disabled = {};
    let load;
    definitions[name].initComponent.call({
        pveSelNode: { data: { node: 'pve01', vmid: 101 } },
        down: (key) => ({
            setValue: (value) => { values[key] = value; },
            setDisabled: (value) => { disabled[key] = value; },
            setMaxValue() {},
        }),
        setLoading() {}, callParent() {},
        on: (_, handler) => { load = handler; },
    });
    await load();
    return { values, disabled };
}

(async () => {
    const node = await render('PVE.node.NvkvmGpu');
    console.log(node.values['#booked']);
    console.log(node.values['#next']);
    console.log('next-start total including pending: 9728 MiB');
    failConfig = true;
    let vm = await render('PVE.qemu.NvkvmGpu');
    console.log('Unrelated VM disappeared:', vm.values['#status'], 'save disabled:', vm.disabled['#save']);
    failConfig = false;
    pool.pool_mib = null;
    pool.pool_error = 'Missing GPU pool at /run/nvkvm/gpu0.pool.';
    vm = await render('PVE.qemu.NvkvmGpu');
    console.log('GPU enabled:', vm.values['#enabled'], 'save disabled:', vm.disabled['#save'], 'status:', vm.values['#status']);
    console.log('disable payload without a pool:', JSON.stringify(context.module.exports.configChange(
        { args: args(4096), hookscript: context.module.exports.HOOKSCRIPT }, { enabled: false }, null)));
})().catch((error) => { console.error(error); process.exitCode = 1; });
JS
```

```text
9216 MiB configured in total, 9216 MiB for VMs that start at boot.
The pool becomes 8192 MiB at the next host boot.
next-start total including pending: 9728 MiB
Unrelated VM disappeared: Configuration file for VM 103 does not exist save disabled: true
GPU enabled: true save disabled: true status: Missing GPU pool at /run/nvkvm/gpu0.pool.
disable payload without a pool: {"delete":"args,hookscript"}
```

### E. Hook storage

```sh
pve 'dpkg -L nvkvm-pve-pool nvkvm-pve-ui; ls -l /usr/libexec/nvkvm-pve-pool.py /OS-Drive/nvkvm-live-9038/native/snippets/nvkvm-pve-pool.py'
pve 'perl -MPVE::GuestHelpers -e '\''eval { my $cfg = { ids => {} }; PVE::GuestHelpers::check_hookscript("trial:snippets/nvkvm-pve-pool.py", $cfg); }; print $@'\'''
```

Neither package listed a snippet volume. The live snippet was a symlink to `/usr/libexec/nvkvm-pve-pool.py`. The synthetic config returned `storage 'trial' does not exist` before any storage activation.

### F. Template rewrite

```sh
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import runpy
from html.parser import HTMLParser

patch = runpy.run_path("packaging/nvkvm-pve-ui.py")
template = '<script src="/pve2/js/pvemanagerlib.js"\n        defer></script>\n'
page = patch["with_panel"](template, "1.1-1")
print(page, end="")

class ScriptURLs(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag == "script":
            print("script attrs:", attrs)

ScriptURLs().feed(page)
template = '<!-- keep the nvkvm-pve-ui configuration note -->\n' + template
print("unrelated line survives revert:", "configuration note" in patch["without_lines"](template))
PY
```

```text
<script src="/pve2/js/pvemanagerlib.js"
    <script type="text/javascript" src="/pve2/js/nvkvm-pve-ui.js?ver=1.1-1"></script> <!-- nvkvm-pve-ui -->
        defer></script>
script attrs: [('src', '/pve2/js/pvemanagerlib.js'), ('<script', None), ('type', 'text/javascript'), ('src', '/pve2/js/nvkvm-pve-ui.js?ver=1.1-1')]
unrelated line survives revert: False
```

### G. Invalid reserve status

```sh
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import os
from pathlib import Path
import runpy

helper = runpy.run_path("packaging/nvkvm-pve-pool.py")
pool_fd = os.memfd_create("synthetic-gpu-pool")
os.ftruncate(pool_fd, 9216)
pool = Path(f"/proc/self/fd/{pool_fd}")
config_fd = os.memfd_create("synthetic-config")
os.write(config_fd, b"host_reserve_mib=1G\n")
config = Path(f"/proc/self/fd/{config_fd}")
try:
    print(helper["status"](pool, config, ""))
except SystemExit as error:
    print("status exits without JSON:", error)
PY
```

```text
status exits without JSON: host_reserve_mib in /proc/self/fd/5 must be a whole number of MiB
```

### H. Driver compatibility check

`strings "$qemu" | rg -F 'use vram-pool and positive vram-mib together on 595.91.07'`, with `qemu` from probe C, returned `nvkvm: use vram-pool and positive vram-mib together on 595.91.07`. The running host reported `595.91.07`, so this was a source and binary inspection rather than a cross-driver startup test.
