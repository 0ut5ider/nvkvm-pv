# ABOUTME: Proxmox API at /nodes/{node}/nvkvm: GPU pool status and the host reserve setting.
# ABOUTME: Both calls run the pool helper as root in pvedaemon; the helper owns all checks.
package PVE::API2::Nvkvm;

use strict;
use warnings;

use JSON;
use PVE::JSONSchema qw(get_standard_option);
use PVE::RESTHandler;
use PVE::Tools qw(run_command);

use base qw(PVE::RESTHandler);

my $HELPER = '/usr/libexec/nvkvm-pve-pool.py';

my $helper = sub {
    my (@args) = @_;
    my $out = '';
    my $err = '';
    run_command(
        ['/usr/bin/python3', $HELPER, @args],
        outfunc => sub { $out .= shift . "\n" },
        errfunc => sub { $err .= shift . "\n" },
        timeout => 20,
        noerr => 1,
    ) == 0 or die "nvkvm: " . ($err || "pool helper failed") . "\n";
    return $out;
};

__PACKAGE__->register_method({
    name => 'status',
    path => '',
    method => 'GET',
    protected => 1, # The pool and NVML are root only.
    proxyto => 'node', # Run on the node in the URL, not the node serving the request.
    description => "GPU 0, its guest memory pool, and the memory running VMs hold.",
    permissions => {
        check => ['perm', '/nodes/{node}', ['Sys.Audit']],
    },
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
        },
    },
    returns => { type => 'object' },
    code => sub {
        return decode_json($helper->('--status'));
    },
});

__PACKAGE__->register_method({
    name => 'set_reserve',
    path => '',
    method => 'PUT',
    protected => 1,
    proxyto => 'node',
    description => "Set the GPU memory kept for the host. The pool changes at the next host boot.",
    permissions => {
        check => ['perm', '/nodes/{node}', ['Sys.Modify']],
    },
    parameters => {
        additionalProperties => 0,
        properties => {
            node => get_standard_option('pve-node'),
            'host-reserve-mib' => {
                type => 'integer',
                minimum => 0,
                maximum => 1048576,
                description => "GPU memory in MiB that guests cannot use.",
            },
        },
    },
    returns => { type => 'null' },
    code => sub {
        my ($param) = @_;
        $helper->('--set-reserve', $param->{'host-reserve-mib'});
        return undef;
    },
});

1;
