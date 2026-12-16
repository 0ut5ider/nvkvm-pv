#!/bin/bash
# ABOUTME: Build a trial Proxmox package from pinned local inputs in a disposable tree.
# ABOUTME: Keep both Proxmox targets and apply its patches before the nvkvm series.
set -euo pipefail
[[ $# == 4 && $1 == --output && $2 =~ ^/work/trial[0-9]+$ && $3 == --revision && $4 =~ ^nvkvm[0-9]+$ ]]
revision=$4
[[ $PWD == /work && ! -e $2 && ! -L $2 && -d inputs && -d nvkvm ]]
if compgen -G "/work/pve-qemu-kvm*11.1.3-4+$revision*" >/dev/null; then
    echo "Use a fresh work directory to preserve the previous package" >&2
    exit 1
fi
echo "Creating new package tree in $2"
echo "59a76cf1f21ccb66564e3562ec702c3d1827dc028465e47bafb4b3573e8473a4  inputs/source.tgz" | sha256sum -c -
grep -q '^pve-qemu-kvm (11.1.3-4)' inputs/debian/changelog
mkdir "$2"
cd "$2"
tar -xzf ../inputs/source.tgz --strip-components=1 --exclude='*/pc-bios/dtb' --exclude='*/roms/edk2'
[[ $(cat VERSION) == 11.1.3 ]]
cp -a ../inputs/debian .
for name in keycodemapdb berkeley-softfloat-3 berkeley-testfloat-3; do
    mkdir "subprojects/$name"
    tar -xf "../inputs/$name.tar" -C "subprojects/$name"
    if [[ -d subprojects/packagefiles/$name ]]; then
        cp -a "subprojects/packagefiles/$name/." "subprojects/$name/"
    fi
    cp "../inputs/$name.hash" "subprojects/$name/.meson-subproject-wrap-hash.txt"
done
# Apply the same firmware exclusions as the Proxmox packaging Makefile.
python3 - <<'PY'
from pathlib import Path
import re
makefile = Path("../inputs/Makefile").read_text()
patterns = makefile.split("PC_BIOS_FW_PURGE_LIST_IN =",1)[1].split("BLOB_PURGE_SED_CMDS",1)[0]
patterns = patterns.replace(chr(92), " ").split()
if len(patterns) != 12:
    raise SystemExit(patterns)
rx = re.compile("|".join(patterns))
bios = Path("pc-bios")
for path in bios.rglob("*"):
    if path.is_file() and rx.search(str(path)):
        print("Removing excluded firmware",path)
        path.unlink()
meson = bios / "meson.build"
meson.write_text("".join(line for line in meson.read_text().splitlines(True)
                         if "subdir('dtb')" not in line and not rx.search(line)))
PY
printf '%s\n' 'Proxmox pve-qemu cd343f6d593756a0b3d80663f0c8ac7ca7d4b8fe' 'QEMU 005c61c0ef6f6ae615283440b4bb7be51b2c6ddd' >debian/SOURCE
sed -i "1s/11.1.3-4/11.1.3-4+$revision/" debian/changelog
mkdir debian/patches/nvkvm
for patch in ../nvkvm/patches/*.patch; do
    # Quilt parses a heading in the SDL patch as a file header.
    sed '1,/^diff --git /s/^--- /    --- /' "$patch" >"debian/patches/nvkvm/${patch##*/}"
    echo "nvkvm/${patch##*/}" >>debian/patches/series
done
sed -i '/^CFLAGS += -Wall/s/$/ -DNVKVM_STUB_EMBEDDED/' debian/rules
dpkg-source --before-build .
src=../nvkvm/src
make -C "$src/stub"
dest=hw/misc
mkdir "$dest/nvkvm_inc"
cp "$src"/qemu/*.{c,h} "$src/stub/nvkvm_stub_bin.h" "$dest/"
cp "$src"/{abi,common}/*.h "$dest/nvkvm_inc/"
cp "$src/qemu/nvkvm_linux_types.h" "$dest/nvkvm_inc/linux_types_compat.h"
sed -i -E 's#"\.\./\.\./src/(common|abi)/([A-Za-z0-9_]+\.h)"#"nvkvm_inc/\2"#g' "$dest"/*.{c,h}
sed -i 's|#include <linux/types.h>|#include "linux_types_compat.h"|g' "$dest/nvkvm_inc/"*.h
dpkg-buildpackage -b -us -uc -j12
