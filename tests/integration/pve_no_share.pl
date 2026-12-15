#!/usr/bin/perl
# ABOUTME: Generate pve01 trial commands without the volatile development share.
# ABOUTME: Compare arguments in memory without updating or starting any VM.
use strict;
use warnings;
use PVE::QemuServer;
use PVE::QemuConfig;
use PVE::Storage;
use JSON;

die "expected --check\n" unless @ARGV == 1 && $ARGV[0] eq '--check';
my $base = '/dev/shm/nv-stable';
sub same_file {
    my ($left, $right) = @_;
    my @a = stat $left or die "$left: $!";
    my @b = stat $right or die "$right: $!";
    return $a[0] == $b[0] && $a[1] == $b[1];
}
die "expected isolated manager\n" unless
    same_file('/run/qemu-server', "$base/runC10/runtime")
    && same_file('/usr/bin/kvm', "$base/pve-trial2/usr/bin/kvm")
    && !same_file('/run', '/proc/1/root/run');

sub command {
    my ($id, $args) = @_;
    my $cfg = PVE::QemuConfig->load_config($id);
    $cfg->{args} = $args if defined $args;
    my ($cmd) = PVE::QemuServer::config_to_command(
        PVE::Storage::config(), $id, $cfg, PVE::QemuServer::load_defaults(), {});
    return $cmd;
}

my $share = "local,path=$base/nvkvm-v0.2.5,mount_tag=nvkvm_src,security_model=none,readonly=on";
my %budgets = (999045 => 4096, 999046 => 3072, 999047 => 2048);
for my $id (sort keys %budgets) {
    my $device = "virtio-nvgpu-pci-non-transitional,id=nvkvm0,vram-mib=$budgets{$id},vram-pool=/run/nvkvm/gpu0.pool";
    my $args = "-device $device -device nvkvm-gpu,addr=7";
    my $original = PVE::QemuConfig->load_config($id);
    die "unexpected args for $id\n" unless $original->{args} eq "$args -virtfs $share";
    my $expected = command($id, undef);
    my @indices = grep { $expected->[$_] eq '-virtfs' } 0 .. $#$expected;
    die "unexpected share for $id\n" unless @indices == 1 && $expected->[$indices[0]+1] eq $share;
    splice @$expected, $indices[0], 2;
    my $actual = command($id, $args);
    die "other command changes for $id\n" unless encode_json($expected) eq encode_json($actual);
    die "temporary dependency for $id\n" if grep { m{/dev/shm/|nvkvm_src|^-virtfs$} } @$actual;
    my $disk = "/OS-Drive/nvkvm-live-9038/native/images/$id/vm-$id-disk-0.qcow2";
    for my $required ($device, 'nvkvm-gpu,addr=7', $disk) {
        die "missing or duplicate $required\n" unless 1 == grep { index($_, $required) >= 0 } @$actual;
    }
    die "config changed for $id\n" unless PVE::QemuConfig->load_config($id)->{digest} eq $original->{digest};
    print "PASS $id --args '$args'\n";
}
