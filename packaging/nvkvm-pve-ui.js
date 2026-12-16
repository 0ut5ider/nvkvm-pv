// ABOUTME: Adds a "GPU (nvkvm)" panel to each Proxmox VM that edits its nvkvm GPU budget.
// ABOUTME: The panel rewrites only the nvkvm devices in the VM's args line; Proxmox applies it at next start.
'use strict';

const NvkvmArgs = (function () {
    // These match the pool helper in /usr/libexec/nvkvm-pve-pool.py.
    const BUDGET_MIB = 9216;
    const POOL = '/run/nvkvm/gpu0.pool';
    const HOOKSCRIPT = 'trial:snippets/nvkvm-pve-pool.py';
    const GPU_DEVICE = 'virtio-nvgpu-pci-non-transitional';
    const DISPLAY_DEVICE = 'nvkvm-gpu,addr=7';

    const isDeviceOption = (token) => token === '-device' || token === '--device';

    // Proxmox splits args like a shell. Only plain words are safe to rewrite here.
    function tokens(args) {
        const text = (args || '').trim();
        if (/["'\\]/.test(text)) {
            throw new Error('The args line has quotes or escapes. Edit it with qm set.');
        }
        return text === '' ? [] : text.split(/\s+/);
    }

    function deviceIndexes(words, prefix) {
        const found = [];
        for (let i = 0; i + 1 < words.length; i++) {
            if (isDeviceOption(words[i]) && words[i + 1].split(',')[0] === prefix) {
                found.push(i);
            }
        }
        return found;
    }

    function parseMib(value) {
        const text = String(value);
        if (!/^[1-9][0-9]{0,3}$/.test(text) || Number(text) > BUDGET_MIB) {
            throw new Error(`GPU memory must be a whole number of MiB from 1 to ${BUDGET_MIB}.`);
        }
        return Number(text);
    }

    // Returns { enabled, mib, display } or throws when the args line is not safe to edit.
    function read(args) {
        const words = tokens(args);
        if (words.some((w, i) => (w === '-set' || w === '--set') && /\.vram-(pool|mib)=/.test(words[i + 1] || ''))) {
            throw new Error('The args line sets the GPU budget with -set. Edit it with qm set.');
        }
        const gpus = deviceIndexes(words, GPU_DEVICE);
        const displays = deviceIndexes(words, 'nvkvm-gpu');
        if (words.some((w) => w.startsWith('virtio-nvgpu') && w.split(',')[0] !== GPU_DEVICE)) {
            throw new Error(`Only ${GPU_DEVICE} is supported. Edit the args line with qm set.`);
        }
        if (gpus.length === 0) {
            if (displays.length) {
                throw new Error('The args line has an nvkvm display without a GPU. Edit it with qm set.');
            }
            return { enabled: false, mib: null, display: false };
        }
        if (gpus.length > 1 || displays.length > 1) {
            throw new Error('The args line has more than one nvkvm device. Edit it with qm set.');
        }
        const fields = words[gpus[0] + 1].split(',');
        const pools = fields.filter((f) => f.startsWith('vram-pool='));
        const sizes = fields.filter((f) => f.startsWith('vram-mib='));
        if (pools.length !== 1 || pools[0] !== `vram-pool=${POOL}` || sizes.length !== 1) {
            throw new Error(`The GPU must have one vram-mib and vram-pool=${POOL}. Edit it with qm set.`);
        }
        return { enabled: true, mib: parseMib(sizes[0].slice('vram-mib='.length)), display: displays.length === 1 };
    }

    // Returns the args line with the nvkvm devices set to the wanted state. Other words keep their order.
    function write(args, wanted) {
        const current = read(args);
        let words = tokens(args);
        if (!wanted.enabled) {
            const drop = new Set();
            for (const i of [...deviceIndexes(words, GPU_DEVICE), ...deviceIndexes(words, 'nvkvm-gpu')]) {
                drop.add(i);
                drop.add(i + 1);
            }
            return words.filter((_, i) => !drop.has(i)).join(' ');
        }
        const mib = parseMib(wanted.mib);
        if (current.enabled) {
            const at = deviceIndexes(words, GPU_DEVICE)[0] + 1;
            words[at] = words[at].split(',').map((f) => (f.startsWith('vram-mib=') ? `vram-mib=${mib}` : f)).join(',');
            return words.join(' ');
        }
        words = words.concat(['-device', `${GPU_DEVICE},id=nvkvm0,vram-mib=${mib},vram-pool=${POOL}`,
            '-device', DISPLAY_DEVICE]);
        return words.join(' ');
    }

    // Returns the API parameters that move a VM config to the wanted GPU state.
    function configChange(config, wanted) {
        const params = {};
        const remove = [];
        const args = write(config.args, wanted);
        if (args !== (config.args || '').trim()) {
            if (args === '') {
                remove.push('args');
            } else {
                params.args = args;
            }
        }
        if (wanted.enabled && !config.hookscript) {
            params.hookscript = HOOKSCRIPT;
        } else if (wanted.enabled && config.hookscript !== HOOKSCRIPT) {
            throw new Error(`The VM already uses hookscript ${config.hookscript}. nvkvm needs ${HOOKSCRIPT}.`);
        } else if (!wanted.enabled && config.hookscript === HOOKSCRIPT) {
            remove.push('hookscript');
        }
        if (remove.length) {
            params.delete = remove.join(',');
        }
        return params;
    }

    // Adds up GPU budgets for the other VMs on the node. Each entry is { vmid, running, args }.
    function poolUse(vms, ownVmid) {
        const use = { configured: 0, running: 0, unreadable: [] };
        for (const vm of vms) {
            if (String(vm.vmid) === String(ownVmid)) {
                continue;
            }
            let gpu;
            try {
                gpu = read(vm.args);
            } catch (error) {
                use.unreadable.push(vm.vmid);
                continue;
            }
            if (gpu.enabled) {
                use.configured += gpu.mib;
                if (vm.running) {
                    use.running += gpu.mib;
                }
            }
        }
        return use;
    }

    return { BUDGET_MIB, POOL, HOOKSCRIPT, read, write, configChange, poolUse };
})();

if (typeof module !== 'undefined') {
    module.exports = NvkvmArgs;
}

if (typeof Ext !== 'undefined') {
    Ext.define('PVE.qemu.NvkvmGpu', {
        extend: 'Ext.form.Panel',
        alias: 'widget.pveNvkvmGpu',

        bodyPadding: 10,
        scrollable: true,

        initComponent: function () {
            const me = this;
            const nodename = me.pveSelNode.data.node;
            const vmid = me.pveSelNode.data.vmid;
            const baseUrl = `/nodes/${nodename}/qemu/${vmid}`;
            let loaded = null;

            const setStatus = (text) => me.down('#status').setValue(text);

            const load = async function () {
                me.setLoading(true);
                try {
                    const config = (await Proxmox.Async.api2({ url: `${baseUrl}/config` })).result.data;
                    const list = (await Proxmox.Async.api2({ url: `/nodes/${nodename}/qemu` })).result.data;
                    const others = [];
                    for (const vm of list) {
                        if (String(vm.vmid) === String(vmid)) {
                            continue;
                        }
                        const running = vm.status === 'running';
                        const other = (await Proxmox.Async.api2({
                            url: `/nodes/${nodename}/qemu/${vm.vmid}/config`,
                            params: running ? { current: 1 } : {},
                        })).result.data;
                        others.push({ vmid: vm.vmid, running, args: other.args });
                    }
                    const use = NvkvmArgs.poolUse(others, vmid);
                    let gpu;
                    let problem = '';
                    try {
                        gpu = NvkvmArgs.read(config.args);
                    } catch (error) {
                        problem = error.message;
                        gpu = { enabled: false, mib: null, display: false };
                    }
                    loaded = { config, gpu, use, problem };
                    me.down('#enabled').setValue(gpu.enabled);
                    me.down('#mib').setValue(gpu.mib || 1024);
                    me.down('#mib').setDisabled(!gpu.enabled);
                    me.down('#pool').setValue(Ext.String.format(
                        gettext('{0} MiB pool. Other VMs: {1} MiB configured, {2} MiB held by running VMs.'),
                        NvkvmArgs.BUDGET_MIB, use.configured, use.running));
                    let note = problem || (gpu.enabled
                        ? Ext.String.format(gettext('GPU on, {0} MiB.'), gpu.mib)
                        : gettext('GPU off.'));
                    if (use.unreadable.length) {
                        note += ' ' + Ext.String.format(gettext('Not counted, args not readable: {0}.'),
                            use.unreadable.join(', '));
                    }
                    setStatus(note);
                    me.down('#save').setDisabled(!!problem);
                } catch (response) {
                    setStatus(response.htmlStatus || String(response.message || response));
                    me.down('#save').setDisabled(true);
                } finally {
                    me.setLoading(false);
                }
            };

            const save = async function () {
                if (!loaded || loaded.problem) {
                    return;
                }
                const wanted = {
                    enabled: me.down('#enabled').getValue(),
                    mib: me.down('#mib').getValue(),
                };
                let params;
                try {
                    params = NvkvmArgs.configChange(loaded.config, wanted);
                } catch (error) {
                    Ext.Msg.alert(gettext('Error'), Ext.htmlEncode(error.message));
                    return;
                }
                if (!Object.keys(params).length) {
                    setStatus(gettext('No change.'));
                    return;
                }
                if (wanted.enabled && loaded.use.configured + Number(wanted.mib) > NvkvmArgs.BUDGET_MIB) {
                    const ok = await new Promise((resolve) => Ext.Msg.confirm(gettext('Pool overbooked'),
                        Ext.String.format(gettext('All GPU VMs together would ask for {0} MiB of a {1} MiB pool. '
                            + 'A VM that does not fit will fail to start. Save anyway?'),
                        loaded.use.configured + Number(wanted.mib), NvkvmArgs.BUDGET_MIB),
                        (answer) => resolve(answer === 'yes')));
                    if (!ok) {
                        return;
                    }
                }
                params.digest = loaded.config.digest;
                me.setLoading(true);
                try {
                    await Proxmox.Async.api2({ url: `${baseUrl}/config`, method: 'PUT', params });
                } catch (response) {
                    Ext.Msg.alert(gettext('Error'), response.htmlStatus);
                } finally {
                    me.setLoading(false);
                }
                await load();
                setStatus(me.down('#status').getValue() + ' '
                    + gettext('Saved. The change takes effect when the VM next starts.'));
            };

            me.items = [
                {
                    xtype: 'displayfield',
                    itemId: 'status',
                    fieldLabel: gettext('Status'),
                    labelWidth: 140,
                },
                {
                    xtype: 'displayfield',
                    itemId: 'pool',
                    fieldLabel: gettext('GPU pool'),
                    labelWidth: 140,
                },
                {
                    xtype: 'proxmoxcheckbox',
                    itemId: 'enabled',
                    fieldLabel: gettext('Share host GPU'),
                    labelWidth: 140,
                    listeners: {
                        change: (field, value) => me.down('#mib').setDisabled(!value),
                    },
                },
                {
                    xtype: 'proxmoxintegerfield',
                    itemId: 'mib',
                    fieldLabel: gettext('GPU memory (MiB)'),
                    labelWidth: 140,
                    minValue: 1,
                    maxValue: NvkvmArgs.BUDGET_MIB,
                    step: 256,
                    allowBlank: false,
                },
                {
                    xtype: 'displayfield',
                    labelWidth: 140,
                    value: gettext('Changes apply at the next VM start. Root only, because Proxmox restricts the args line to root@pam.'),
                },
            ];
            me.tbar = [
                { text: gettext('Save'), itemId: 'save', disabled: true, handler: () => save() },
                { text: gettext('Reload'), handler: () => load() },
            ];
            me.callParent();
            me.on('afterrender', () => load(), me, { single: true });
        },
    });

    // Adds the panel after Options in each VM's config menu.
    Ext.define(null, {
        override: 'PVE.panel.Config',
        initComponent: function () {
            const me = this;
            if (me.isXType('PVE.qemu.Config') && !me.pveSelNode.data.template && Array.isArray(me.items)) {
                const options = me.items.findIndex((item) => item && item.itemId === 'options');
                me.items.splice(options < 0 ? me.items.length : options + 1, 0, {
                    title: gettext('GPU (nvkvm)'),
                    itemId: 'nvkvm-gpu',
                    iconCls: 'fa fa-microchip',
                    xtype: 'pveNvkvmGpu',
                });
            }
            me.callParent(arguments);
        },
    });
}
