// ABOUTME: Check how the Proxmox GPU panel reads and rewrites a VM's nvkvm args line.
// ABOUTME: Run with: node --test tests/integration/test_pve_ui.js
'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const path = require('node:path');

const NvkvmArgs = require(path.join(__dirname, '../../packaging/nvkvm-pve-ui.js'));

const pve01 = '-device virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib=4096,'
    + 'vram-pool=/run/nvkvm/gpu0.pool -device nvkvm-gpu,addr=7';

test('reads the pve01 desktop VM', () => {
    assert.deepEqual(NvkvmArgs.read(pve01), { enabled: true, mib: 4096, display: true });
});

test('reads a VM without args as off', () => {
    assert.deepEqual(NvkvmArgs.read(undefined), { enabled: false, mib: null, display: false });
    assert.deepEqual(NvkvmArgs.read('-cpu host'), { enabled: false, mib: null, display: false });
});

test('changes only the budget and keeps other words in order', () => {
    const args = `-virtfs local,path=/mnt/share ${pve01} -smbios type=0`;
    assert.equal(NvkvmArgs.write(args, { enabled: true, mib: 2048 }),
        args.replace('vram-mib=4096', 'vram-mib=2048'));
});

test('turning the GPU off removes both nvkvm devices and nothing else', () => {
    assert.equal(NvkvmArgs.write(`-cpu host ${pve01}`, { enabled: false }), '-cpu host');
    assert.equal(NvkvmArgs.write(pve01, { enabled: false }), '');
});

test('turning the GPU on writes what the pool hook accepts', () => {
    assert.equal(NvkvmArgs.write('', { enabled: true, mib: 4096 }), pve01);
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
        assert.throws(() => NvkvmArgs.write(args, { enabled: false }), Error, args);
    }
});

test('budget must be a whole MiB count inside the pool', () => {
    for (const mib of [0, -1, 9217, 1.5, '1e3', '0100', '']) {
        assert.throws(() => NvkvmArgs.write(pve01, { enabled: true, mib }), /from 1 to 9216/, String(mib));
    }
    assert.match(NvkvmArgs.write(pve01, { enabled: true, mib: 9216 }), /vram-mib=9216,/);
});

test('config change sets args and the pool hook', () => {
    assert.deepEqual(NvkvmArgs.configChange({}, { enabled: true, mib: 4096 }),
        { args: pve01, hookscript: NvkvmArgs.HOOKSCRIPT });
    assert.deepEqual(NvkvmArgs.configChange({ args: pve01, hookscript: NvkvmArgs.HOOKSCRIPT },
        { enabled: true, mib: 4096 }), {});
    assert.deepEqual(NvkvmArgs.configChange({ args: pve01, hookscript: NvkvmArgs.HOOKSCRIPT },
        { enabled: false }), { delete: 'args,hookscript' });
    assert.deepEqual(NvkvmArgs.configChange({ args: `-cpu host ${pve01}`, hookscript: 'local:snippets/other.pl' },
        { enabled: false }), { args: '-cpu host' });
});

test('config change refuses to replace another hookscript', () => {
    assert.throws(() => NvkvmArgs.configChange({ hookscript: 'local:snippets/other.pl' },
        { enabled: true, mib: 1024 }), /already uses hookscript/);
});

test('pool use counts other GPU VMs and names unreadable ones', () => {
    const vms = [
        { vmid: 999045, running: true, args: pve01 },
        { vmid: 999046, running: false, args: pve01.replace('4096', '3072') },
        { vmid: 999047, running: true, args: pve01.replace('4096', '2048') },
        { vmid: 100, running: true },
        { vmid: 9024, running: false, args: '-append "x y"' },
    ];
    assert.deepEqual(NvkvmArgs.poolUse(vms, '999047'), { configured: 7168, running: 4096, unreadable: [9024] });
});
