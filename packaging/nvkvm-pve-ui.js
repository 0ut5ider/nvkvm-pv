// ABOUTME: Adds "GPU (nvkvm)" panels to the Proxmox web UI: per VM (GPU on/off, budget, display) and per node (pool).
// ABOUTME: The VM panel rewrites only the nvkvm devices in the args line; Proxmox applies it at the next VM start.
// No 'use strict' here: ExtJS callParent finds its caller through Function.caller, which strict mode hides.

const NvkvmArgs = (function () {
    // These match the pool helper in /usr/libexec/nvkvm-pve-pool.py.
    const POOL = '/run/nvkvm/gpu0.pool';
    const MAX_POOL_MIB = 1048576;
    const GPU_DEVICE = 'virtio-nvgpu-pci-non-transitional';
    const DISPLAY_DEVICE = 'nvkvm-gpu,addr=7';

    const isDeviceOption = (token) => token === '-device' || token === '--device';

    // The display device sits at PCI slot 7. On i440fx Proxmox puts its first SATA controller there,
    // so QEMU refuses to start; only q35 machines are known to work.
    const isQ35 = (machine) => /q35/.test(machine || '');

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

    function parseMib(value, limit) {
        const text = String(value);
        if (!/^[1-9][0-9]{0,6}$/.test(text) || Number(text) > limit) {
            throw new Error(`GPU memory must be a whole number of MiB from 1 to ${limit}.`);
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
        return {
            enabled: true,
            mib: parseMib(sizes[0].slice('vram-mib='.length), MAX_POOL_MIB),
            display: displays.length === 1,
        };
    }

    function dropDevices(words, prefixes) {
        const drop = new Set();
        for (const prefix of prefixes) {
            for (const i of deviceIndexes(words, prefix)) {
                drop.add(i);
                drop.add(i + 1);
            }
        }
        return words.filter((_, i) => !drop.has(i));
    }

    // Returns the args line with the nvkvm devices in the wanted state { enabled, mib, display }.
    // The budget may not exceed the pool. Other words keep their order.
    function write(args, wanted, poolMib) {
        const current = read(args);
        let words = tokens(args);
        if (!wanted.enabled) {
            return dropDevices(words, [GPU_DEVICE, 'nvkvm-gpu']).join(' ');
        }
        if (!poolMib) {
            throw new Error('The GPU pool is not available, so the GPU cannot be turned on or resized.');
        }
        const mib = parseMib(wanted.mib, poolMib);
        if (current.enabled) {
            const at = deviceIndexes(words, GPU_DEVICE)[0] + 1;
            words[at] = words[at].split(',').map((f) => (f.startsWith('vram-mib=') ? `vram-mib=${mib}` : f)).join(',');
        } else {
            words = words.concat(['-device', `${GPU_DEVICE},id=nvkvm0,vram-mib=${mib},vram-pool=${POOL}`]);
        }
        if (wanted.display && !current.display) {
            words = words.concat(['-device', DISPLAY_DEVICE]);
        } else if (!wanted.display && current.display) {
            words = dropDevices(words, ['nvkvm-gpu']);
        }
        return words.join(' ');
    }

    // Returns the API parameters that move a VM config to the wanted GPU state. hookscript is the
    // host's nvkvm hookscript volume from the pool status, or null when it is not installed.
    function configChange(config, wanted, poolMib, hookscript) {
        const params = {};
        const remove = [];
        if (wanted.enabled && wanted.display && !read(config.args).display && !isQ35(config.machine)) {
            throw new Error('The display device needs the q35 machine type. On i440fx it collides with the '
                + 'SATA controller at PCI slot 7. Turn the display device off, or change the machine type.');
        }
        const args = write(config.args, wanted, poolMib);
        if (args !== (config.args || '').trim()) {
            if (args === '') {
                remove.push('args');
            } else {
                params.args = args;
            }
        }
        if (wanted.enabled && !hookscript) {
            throw new Error('The nvkvm hookscript is not installed on this host, so the GPU cannot be turned on. '
                + 'See the GPU (nvkvm) panel of the node.');
        }
        if (wanted.enabled && !config.hookscript) {
            params.hookscript = hookscript;
        } else if (wanted.enabled && config.hookscript !== hookscript) {
            throw new Error(`The VM already uses hookscript ${config.hookscript}. nvkvm needs ${hookscript}.`);
        } else if (!wanted.enabled && hookscript && config.hookscript === hookscript) {
            remove.push('hookscript');
        }
        if (remove.length) {
            params.delete = remove.join(',');
        }
        return params;
    }

    // Adds up GPU budgets for VMs other than ownVmid. Each entry is { vmid, error, [field] }; field
    // picks the args to count, for example the args a VM will start with next.
    function configured(vms, ownVmid, field = 'args') {
        const use = { mib: 0, unreadable: [] };
        for (const vm of vms) {
            if (String(vm.vmid) === String(ownVmid)) {
                continue;
            }
            try {
                if (vm.error) {
                    throw new Error(vm.error);
                }
                const gpu = read(vm[field]);
                if (gpu.enabled) {
                    use.mib += gpu.mib;
                }
            } catch (error) {
                use.unreadable.push(vm.vmid);
            }
        }
        return use;
    }

    // Returns the node panel rows for GPU VMs and VMs that could not be read, with the totals as each
    // VM starts next. Each entry is { vmid, name, running, onboot, nextArgs, error }.
    function bookings(vms) {
        const rows = [];
        for (const vm of vms) {
            try {
                if (vm.error) {
                    throw new Error(vm.error);
                }
                const gpu = read(vm.nextArgs);
                if (gpu.enabled) {
                    rows.push({ ...vm, mib: gpu.mib, display: gpu.display });
                }
            } catch (error) {
                rows.push({ ...vm, mib: null, display: null, unreadable: true });
            }
        }
        const total = rows.reduce((sum, row) => sum + (row.mib || 0), 0);
        const atBoot = rows.reduce((sum, row) => sum + (row.onboot ? row.mib || 0 : 0), 0);
        return { rows, total, atBoot };
    }

    return { POOL, isQ35, read, write, configChange, configured, bookings };
})();

if (typeof module !== 'undefined') {
    module.exports = NvkvmArgs;
}

if (typeof Ext !== 'undefined') {
    // Every request names its method: Ext.Ajax sends a request that has params as POST, so a read
    // with params would become a config write.
    const NvkvmLoad = {
        // Returns the node's pool status from the nvkvm API.
        status: async (nodename) => (await Proxmox.Async.api2({ url: `/nodes/${nodename}/nvkvm`, method: 'GET' })).result.data,

        // Returns { vmid, name, running, onboot, args, nextArgs, error } for every VM on the node that
        // the user can see. args are what a running VM started with; nextArgs, with pending changes,
        // are what the VM starts with next. A VM whose config cannot be read gets an error instead.
        vms: async function (nodename) {
            const list = (await Proxmox.Async.api2({ url: `/nodes/${nodename}/qemu`, method: 'GET' })).result.data;
            const vms = [];
            for (const vm of list) {
                const running = vm.status === 'running';
                const entry = { vmid: vm.vmid, name: vm.name, running, onboot: false, error: null };
                try {
                    const url = `/nodes/${nodename}/qemu/${vm.vmid}/config`;
                    const next = (await Proxmox.Async.api2({ url, method: 'GET' })).result.data;
                    entry.nextArgs = next.args;
                    entry.onboot = !!next.onboot;
                    entry.args = running
                        ? (await Proxmox.Async.api2({ url, method: 'GET', params: { current: 1 } })).result.data.args
                        : next.args;
                } catch (response) {
                    entry.error = String(response.htmlStatus || response.message || response);
                }
                vms.push(entry);
            }
            return vms;
        },

        message: (response) => response.htmlStatus || Ext.htmlEncode(String(response.message || response)),
    };

    Ext.define('PVE.qemu.NvkvmGpu', {
        extend: 'Ext.form.Panel',
        alias: 'widget.pveNvkvmGpu',

        bodyPadding: 10,
        scrollable: true,
        defaults: { labelWidth: 160 },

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
                    const config = (await Proxmox.Async.api2({ url: `${baseUrl}/config`, method: 'GET' })).result.data;
                    const pool = await NvkvmLoad.status(nodename);
                    const vms = await NvkvmLoad.vms(nodename);
                    const others = NvkvmArgs.configured(vms, vmid, 'nextArgs');
                    const running = vms.some((vm) => String(vm.vmid) === String(vmid) && vm.running);
                    let gpu;
                    let problem = '';
                    try {
                        gpu = NvkvmArgs.read(config.args);
                    } catch (error) {
                        problem = Ext.htmlEncode(error.message);
                        gpu = { enabled: false, mib: null, display: false };
                    }
                    loaded = { config, gpu, pool, problem };
                    me.down('#enabled').setValue(gpu.enabled);
                    me.down('#mib').setMaxValue(pool.pool_mib || 1);
                    me.down('#mib').setValue(gpu.mib || 1024);
                    me.down('#mib').setDisabled(!gpu.enabled);
                    me.down('#display').setValue(gpu.enabled ? gpu.display : NvkvmArgs.isQ35(config.machine));
                    me.down('#display').setDisabled(!gpu.enabled);
                    me.down('#pool').setValue(pool.pool_error ? Ext.htmlEncode(pool.pool_error) : Ext.String.format(
                        gettext('{0} MiB pool, {1} MiB free now. Running VMs hold {2} MiB. '
                            + 'Other GPU VMs are configured for {3} MiB in total.'),
                        pool.pool_mib, pool.free_mib, pool.held_mib, others.mib));
                    let note = problem || (gpu.enabled
                        ? Ext.String.format(gettext('GPU on, {0} MiB.'), gpu.mib)
                        : gettext('GPU off.'));
                    if (!problem && !pool.pool_error && gpu.enabled && !running && gpu.mib > pool.free_mib) {
                        note += ' ' + Ext.String.format(gettext('This VM will not start until {0} MiB are free.'),
                            gpu.mib);
                    }
                    if (others.unreadable.length) {
                        note += ' ' + Ext.String.format(gettext('Not counted, config not readable: VM {0}.'),
                            others.unreadable.join(', '));
                    }
                    for (const hostProblem of [pool.driver_error, pool.hookscript_error]) {
                        if (hostProblem) {
                            note += '<br>' + Ext.htmlEncode(hostProblem);
                        }
                    }
                    setStatus(note);
                    me.down('#save').setDisabled(!!problem);
                } catch (response) {
                    setStatus(NvkvmLoad.message(response));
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
                    display: me.down('#display').getValue(),
                };
                let params;
                try {
                    const pool = loaded.pool;
                    params = NvkvmArgs.configChange(loaded.config, wanted, pool.pool_mib,
                        pool.hookscript_error ? null : pool.hookscript);
                } catch (error) {
                    Ext.Msg.alert(gettext('Error'), Ext.htmlEncode(error.message));
                    return;
                }
                if (!Object.keys(params).length) {
                    setStatus(gettext('No change.'));
                    return;
                }
                params.digest = loaded.config.digest;
                me.setLoading(true);
                let saved = false;
                try {
                    await Proxmox.Async.api2({ url: `${baseUrl}/config`, method: 'PUT', params });
                    saved = true;
                } catch (response) {
                    Ext.Msg.alert(gettext('Error'), NvkvmLoad.message(response));
                } finally {
                    me.setLoading(false);
                }
                await load();
                if (saved) {
                    setStatus(me.down('#status').getValue() + ' '
                        + gettext('Saved. The change takes effect when the VM next starts.'));
                }
            };

            me.items = [
                { xtype: 'displayfield', itemId: 'status', fieldLabel: gettext('Status') },
                { xtype: 'displayfield', itemId: 'pool', fieldLabel: gettext('GPU pool') },
                {
                    xtype: 'proxmoxcheckbox',
                    itemId: 'enabled',
                    fieldLabel: gettext('Share host GPU'),
                    listeners: {
                        change: function (field, value) {
                            me.down('#mib').setDisabled(!value);
                            me.down('#display').setDisabled(!value);
                        },
                    },
                },
                {
                    xtype: 'proxmoxintegerfield',
                    itemId: 'mib',
                    fieldLabel: gettext('GPU memory (MiB)'),
                    minValue: 1,
                    step: 256,
                    allowBlank: false,
                },
                {
                    xtype: 'proxmoxcheckbox',
                    itemId: 'display',
                    fieldLabel: gettext('Display device'),
                    boxLabel: gettext('Needed for a desktop; compute-only VMs can leave it off.'),
                },
                {
                    xtype: 'displayfield',
                    value: gettext('Changes apply at the next VM start. A VM whose GPU memory does not fit in '
                        + 'the free pool does not start. Root only: Proxmox restricts the args line to root@pam.'),
                },
                {
                    xtype: 'displayfield',
                    value: gettext('Not tested with the GPU on, and expected to break it: live migration, '
                        + 'snapshots that include RAM, and hibernation.'),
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

    Ext.define('PVE.node.NvkvmGpu', {
        extend: 'Ext.panel.Panel',
        alias: 'widget.pveNodeNvkvmGpu',

        bodyPadding: 10,
        scrollable: true,

        initComponent: function () {
            const me = this;
            const nodename = me.pveSelNode.data.node;

            const store = Ext.create('Ext.data.Store', {
                fields: ['vmid', 'name', 'running', 'mib', 'display', 'onboot'],
                sorters: 'vmid',
            });

            const load = async function () {
                me.setLoading(true);
                try {
                    const pool = await NvkvmLoad.status(nodename);
                    const vms = await NvkvmLoad.vms(nodename);
                    // Budgets as each VM starts next, so the boot check sees pending changes.
                    const { rows, total, atBoot } = NvkvmArgs.bookings(vms);
                    store.setData(rows.map((row) => ({
                        ...row,
                        display: row.unreadable ? gettext('config not readable')
                            : row.display ? gettext('Yes') : gettext('No'),
                    })));
                    const set = (id, value) => me.down(id).setValue(value);
                    set('#gpu', pool.gpu_error ? Ext.htmlEncode(pool.gpu_error) : Ext.String.format(
                        '{0}, driver {1}, {2} MiB, {3} MiB in use on the card{4}',
                        Ext.htmlEncode(pool.gpu), Ext.htmlEncode(pool.driver), pool.total_mib, pool.used_mib,
                        pool.gpus > 1 ? gettext('. Only GPU 0 is shared.') : ''));
                    set('#pool', pool.pool_error ? Ext.htmlEncode(pool.pool_error) : Ext.String.format(
                        gettext('{0} MiB pool, {1} MiB free. Running VMs hold {2} MiB.'),
                        pool.pool_mib, pool.free_mib, pool.held_mib));
                    let booked = Ext.String.format(gettext('{0} MiB configured in total, {1} MiB for VMs that start at boot.'),
                        total, atBoot);
                    const bootPool = pool.next_pool_mib || pool.pool_mib;
                    if (bootPool && atBoot > bootPool) {
                        booked += ' ' + gettext('Not all VMs that start at boot fit; the last to start will fail.');
                    }
                    set('#booked', booked);
                    const checks = [pool.driver_error, pool.hookscript_error].filter(Boolean).map(Ext.htmlEncode);
                    set('#checks', checks.length ? checks.join('<br>') : Ext.String.format(
                        gettext('Driver {0} is supported. Hookscript {1} is installed.'),
                        Ext.htmlEncode(pool.supported_driver), Ext.htmlEncode(pool.hookscript)));
                    me.down('#reserve').setValue(pool.host_reserve_mib);
                    let next = pool.reserve_error ? Ext.htmlEncode(pool.reserve_error) : '';
                    if (pool.next_pool_mib && pool.next_pool_mib !== pool.pool_mib) {
                        next += Ext.String.format(gettext('The pool becomes {0} MiB at the next host boot.'),
                            pool.next_pool_mib);
                    }
                    set('#next', next);
                } catch (response) {
                    me.down('#pool').setValue(NvkvmLoad.message(response));
                } finally {
                    me.setLoading(false);
                }
            };

            const saveReserve = async function () {
                const reserve = me.down('#reserve').getValue();
                if (reserve === null) {
                    return;
                }
                me.setLoading(true);
                try {
                    await Proxmox.Async.api2({
                        url: `/nodes/${nodename}/nvkvm`,
                        method: 'PUT',
                        params: { 'host-reserve-mib': reserve },
                    });
                } catch (response) {
                    Ext.Msg.alert(gettext('Error'), NvkvmLoad.message(response));
                } finally {
                    me.setLoading(false);
                }
                await load();
            };

            me.tbar = [{ text: gettext('Reload'), handler: () => load() }];
            me.items = [
                {
                    xtype: 'container',
                    defaults: { labelWidth: 160 },
                    items: [
                        { xtype: 'displayfield', itemId: 'gpu', fieldLabel: gettext('GPU') },
                        { xtype: 'displayfield', itemId: 'pool', fieldLabel: gettext('Guest pool') },
                        { xtype: 'displayfield', itemId: 'booked', fieldLabel: gettext('Booked') },
                        { xtype: 'displayfield', itemId: 'checks', fieldLabel: gettext('Host checks') },
                        {
                            xtype: 'fieldcontainer',
                            fieldLabel: gettext('Host reserve (MiB)'),
                            layout: 'hbox',
                            items: [
                                { xtype: 'proxmoxintegerfield', itemId: 'reserve', minValue: 0, step: 256, width: 120 },
                                { xtype: 'button', text: gettext('Save'), margin: '0 0 0 8', handler: () => saveReserve() },
                            ],
                        },
                        { xtype: 'displayfield', itemId: 'next', value: '' },
                    ],
                },
                {
                    xtype: 'grid',
                    title: gettext('GPU VMs'),
                    store: store,
                    columns: [
                        { text: 'ID', dataIndex: 'vmid', width: 90 },
                        { text: gettext('Name'), dataIndex: 'name', flex: 1, renderer: Ext.htmlEncode },
                        { text: gettext('GPU memory (MiB)'), dataIndex: 'mib', width: 150 },
                        { text: gettext('Display'), dataIndex: 'display', width: 130 },
                        {
                            text: gettext('Running'),
                            dataIndex: 'running',
                            width: 90,
                            renderer: Proxmox.Utils.format_boolean,
                        },
                        {
                            text: gettext('Start at boot'),
                            dataIndex: 'onboot',
                            width: 110,
                            renderer: Proxmox.Utils.format_boolean,
                        },
                    ],
                },
            ];
            me.callParent();
            me.on('afterrender', () => load(), me, { single: true });
        },
    });

    // Adds the panels to the VM and node config menus.
    Ext.define(null, {
        override: 'PVE.panel.Config',
        initComponent: function () {
            const me = this;
            const add = function (after, item) {
                const at = me.items.findIndex((entry) => entry && entry.itemId === after);
                me.items.splice(at < 0 ? me.items.length : at + 1, 0, item);
            };
            if (Array.isArray(me.items) && me.isXType('PVE.qemu.Config') && !me.pveSelNode.data.template) {
                add('options', { title: gettext('GPU (nvkvm)'), itemId: 'nvkvm-gpu', iconCls: 'fa fa-microchip',
                    xtype: 'pveNvkvmGpu' });
            }
            if (Array.isArray(me.items) && me.isXType('PVE.node.Config')) {
                add('notes', { title: gettext('GPU (nvkvm)'), itemId: 'nvkvm-gpu', iconCls: 'fa fa-microchip',
                    xtype: 'pveNodeNvkvmGpu' });
            }
            me.callParent(arguments);
        },
    });
}
