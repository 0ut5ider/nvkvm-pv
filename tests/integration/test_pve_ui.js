// ABOUTME: Check how the Proxmox GPU panel reads and rewrites a VM's nvkvm args line.
// ABOUTME: Run with: node --test tests/integration/test_pve_ui.js
'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const path = require('node:path');

const NvkvmArgs = require(path.join(__dirname, '../../packaging/nvkvm-pve-ui.js'));

const GPU = '-device virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib=4096,vram-pool=/run/nvkvm/gpu0.pool';
const pve01 = `${GPU} -device nvkvm-gpu,addr=7`;
const on = (mib, display = true) => ({ enabled: true, mib, display });
const HOOK = 'trial:snippets/nvkvm-pve-pool.py';

test('reads the pve01 desktop VM', () => {
    assert.deepEqual(NvkvmArgs.read(pve01), { enabled: true, mib: 4096, display: true });
    assert.deepEqual(NvkvmArgs.read(GPU), { enabled: true, mib: 4096, display: false });
});

test('reads a VM without args as off', () => {
    assert.deepEqual(NvkvmArgs.read(undefined), { enabled: false, mib: null, display: false });
    assert.deepEqual(NvkvmArgs.read('-cpu host'), { enabled: false, mib: null, display: false });
});

test('reads a budget larger than the current pool so the panel can show it', () => {
    assert.equal(NvkvmArgs.read(pve01.replace('4096', '20000')).mib, 20000);
});

test('changes only the budget and keeps other words in order', () => {
    const args = `-virtfs local,path=/mnt/share ${pve01} -smbios type=0`;
    assert.equal(NvkvmArgs.write(args, on(2048), 9216), args.replace('vram-mib=4096', 'vram-mib=2048'));
});

test('turns the display device off and on without touching the GPU', () => {
    assert.equal(NvkvmArgs.write(`-cpu host ${pve01}`, on(4096, false), 9216), `-cpu host ${GPU}`);
    assert.equal(NvkvmArgs.write(GPU, on(4096, true), 9216), pve01);
});

test('turning the GPU off removes both nvkvm devices and nothing else', () => {
    assert.equal(NvkvmArgs.write(`-cpu host ${pve01}`, { enabled: false }, 9216), '-cpu host');
    assert.equal(NvkvmArgs.write(pve01, { enabled: false }, 9216), '');
    assert.equal(NvkvmArgs.write(GPU, { enabled: false }, 9216), '');
});

test('turning the GPU on writes what the pool hook accepts', () => {
    assert.equal(NvkvmArgs.write('', on(4096), 9216), pve01);
    assert.equal(NvkvmArgs.write('', on(4096, false), 9216), GPU);
});

test('refuses args it cannot rewrite safely', () => {
    for (const args of [
        `${pve01} -device virtio-nvgpu-pci-non-transitional,vram-mib=1,vram-pool=/run/nvkvm/gpu0.pool`,
        pve01.replace('/run/nvkvm/gpu0.pool', '/tmp/other'),
        pve01.replace('vram-mib=4096,', ''),
        pve01.replace('vram-mib=4096', 'vram-mib=4096,vram-mib=1'),
        `${pve01} -set device.nvkvm0.vram-mib=9000`,
        pve01.replace('virtio-nvgpu-pci-non-transitional', 'virtio-nvgpu-pci'),
        '-device nvkvm-gpu,addr=7',
        `-append "quiet splash" ${pve01}`,
    ]) {
        assert.throws(() => NvkvmArgs.read(args), Error, args);
        assert.throws(() => NvkvmArgs.write(args, { enabled: false }, 9216), Error, args);
    }
});

test('budget must be a whole MiB count inside the pool on this host', () => {
    for (const mib of [0, -1, 9217, 1.5, '1e3', '0100', '']) {
        assert.throws(() => NvkvmArgs.write(pve01, on(mib), 9216), /from 1 to 9216/, String(mib));
    }
    assert.match(NvkvmArgs.write(pve01, on(9216), 9216), /vram-mib=9216,/);
    assert.match(NvkvmArgs.write(pve01, on(20000), 23552), /vram-mib=20000,/);
});

test('config change sets args and the pool hook', () => {
    const hook = HOOK;
    assert.deepEqual(NvkvmArgs.configChange({ machine: 'q35' }, on(4096), 9216, HOOK), { args: pve01, hookscript: hook });
    assert.deepEqual(NvkvmArgs.configChange({ args: pve01, hookscript: hook }, on(4096), 9216, HOOK), {});
    assert.deepEqual(NvkvmArgs.configChange({ args: pve01, hookscript: hook }, { enabled: false }, 9216, HOOK),
        { delete: 'args,hookscript' });
    assert.deepEqual(NvkvmArgs.configChange({ args: `-cpu host ${pve01}`, hookscript: 'local:snippets/other.pl' },
        { enabled: false }, 9216, HOOK), { args: '-cpu host' });
});

test('config change refuses to replace another hookscript', () => {
    assert.throws(() => NvkvmArgs.configChange({ hookscript: 'local:snippets/other.pl', machine: 'q35' }, on(1024), 9216, HOOK),
        /already uses hookscript/);
});

test('configured total counts other GPU VMs, running or not, and names unreadable ones', () => {
    const vms = [
        { vmid: 999045, args: pve01 },
        { vmid: 999046, args: pve01.replace('4096', '3072') },
        { vmid: 999047, args: pve01.replace('4096', '2048') },
        { vmid: 100 },
        { vmid: 9024, args: '-append "x y"' },
    ];
    assert.deepEqual(NvkvmArgs.configured(vms, '999047'), { mib: 7168, unreadable: [9024] });
});

test('the panel file is not strict mode, so ExtJS callParent can find its caller', () => {
    // In strict mode Function.caller is null, callParent fails, and the whole Proxmox UI stays gray.
    const source = require('node:fs').readFileSync(path.join(__dirname, '../../packaging/nvkvm-pve-ui.js'), 'utf8');
    assert.doesNotMatch(source, /^\s*['"]use strict['"]/m);
});

test('turning the GPU off works without a pool; turning it on or resizing needs one', () => {
    const config = { args: pve01, hookscript: HOOK, machine: 'q35' };
    assert.deepEqual(NvkvmArgs.configChange(config, { enabled: false }, null, HOOK), { delete: 'args,hookscript' });
    assert.throws(() => NvkvmArgs.configChange(config, on(2048), null, HOOK), /pool is not available/);
    assert.throws(() => NvkvmArgs.configChange({ machine: 'q35' }, on(2048), undefined, HOOK), /pool is not available/);
});

test('the display device is refused on i440fx, where slot 7 holds the SATA controller', () => {
    for (const machine of [undefined, 'pc', 'pc-i440fx-9.2']) {
        assert.throws(() => NvkvmArgs.configChange({ machine }, on(2048), 9216, HOOK), /q35/, String(machine));
        assert.deepEqual(NvkvmArgs.configChange({ machine }, on(2048, false), 9216, HOOK).args, GPU.replace('4096', '2048'));
    }
    assert.ok(NvkvmArgs.configChange({ machine: 'pc-q35-9.2' }, on(2048), 9216, HOOK).args.endsWith('nvkvm-gpu,addr=7'));
    assert.equal(NvkvmArgs.isQ35('q35'), true);
    assert.equal(NvkvmArgs.isQ35(undefined), false);
});

test('a VM whose config could not be read is counted as unreadable, not as an error for the whole panel', () => {
    const vms = [
        { vmid: 101, nextArgs: pve01 },
        { vmid: 103, error: 'Configuration file for VM 103 does not exist' },
    ];
    assert.deepEqual(NvkvmArgs.configured(vms, 999, 'nextArgs'), { mib: 4096, unreadable: [103] });
});

test('boot bookings use the args each VM starts with next, including pending changes', () => {
    const vms = [
        { vmid: 101, onboot: true, running: true, args: pve01, nextArgs: pve01.replace('4096', '4608') },
        { vmid: 102, onboot: true, running: true, args: pve01.replace('4096', '3072'), nextArgs: pve01.replace('4096', '3072') },
        { vmid: 103, onboot: false, running: false, nextArgs: pve01.replace('4096', '2048') },
        { vmid: 104, onboot: true, error: 'gone' },
        { vmid: 100, onboot: true, nextArgs: '-cpu host' },
    ];
    const result = NvkvmArgs.bookings(vms);
    assert.equal(result.total, 9728);
    assert.equal(result.atBoot, 7680);
    assert.deepEqual(result.rows.map((row) => [row.vmid, row.mib, !!row.unreadable]),
        [[101, 4608, false], [102, 3072, false], [103, 2048, false], [104, null, true]]);
});

test('every API request names its method, so a read with params is never sent as a POST', () => {
    // Proxmox.Utils.API2Request has no default method and Ext.Ajax turns a request with params
    // into a POST: GET .../config with current=1 went out as a config write and failed with 400.
    const source = require('node:fs').readFileSync(path.join(__dirname, '../../packaging/nvkvm-pve-ui.js'), 'utf8');
    const calls = source.match(/Proxmox\.Async\.api2\(\{[\s\S]*?\}\)/g);
    assert.ok(calls.length >= 6);
    for (const call of calls) {
        assert.match(call, /method: '(GET|PUT)'/, call);
    }
});

test('the hookscript comes from the host, and the GPU cannot be turned on without it', () => {
    assert.deepEqual(NvkvmArgs.configChange({ machine: 'q35' }, on(1024), 9216, 'local:snippets/nvkvm-pve-pool.py'),
        { args: pve01.replace('4096', '1024'), hookscript: 'local:snippets/nvkvm-pve-pool.py' });
    assert.throws(() => NvkvmArgs.configChange({ machine: 'q35' }, on(1024), 9216, null), /hookscript is not installed/);
    // Turning the GPU off still works; an unknown hookscript is left in place.
    assert.deepEqual(NvkvmArgs.configChange({ args: pve01, hookscript: HOOK }, { enabled: false }, 9216, null),
        { delete: 'args' });
});
