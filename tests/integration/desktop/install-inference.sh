#!/bin/bash
# ABOUTME: Install the tested b8648 CUDA benchmark and its private runtime for one user.
# ABOUTME: Check every copied file before publishing a new directory. Never replace it.
set -euCo pipefail
if [[ $EUID == 0 || $# != 4 || $1 != --bin || $3 != --nvidia ||
      $2 != /* || $4 != /* || $HOME != /* || $HOME == / ]]; then
    echo "Run as the benchmark user with --bin /path/to/build/bin --nvidia /path/to/nvidia" >&2
    exit 2
fi
umask 077
parent=$HOME/.local/share/nvkvm
dest=$parent/llama-b8648-cu128
manifest=$(realpath "$(dirname "$0")/inference.sha256")
verify() {
    (cd "$1" && sha256sum --strict --check "$manifest")
}
if [[ -e $dest || -L $dest ]]; then
    [[ -d $dest && ! -L $dest && -x $dest/llama-bench ]]
    verify "$dest"
    exit 0
fi
files=("$2"/{llama-bench,libggml-base.so.0,libggml-cpu.so,libggml-cuda.so,libggml.so.0,libllama.so.0}
       "$4"/cublas/lib/libcublas{,Lt}.so.12 "$4"/cuda_runtime/lib/libcudart.so.12)
for file in "${files[@]}"; do
    [[ -f $file && -r $file ]] || { echo "Missing $file" >&2; exit 1; }
done
mkdir -p "$parent"
stage=$(mktemp -d "$parent/.build.XXXXXXXX")
echo "Copying runtime files into $stage"
install -m 500 -- "${files[@]}" "$stage/"
verify "$stage"
echo "Moving $stage to $dest without replacing existing files"
mv -Tn -- "$stage" "$dest"
test ! -e "$stage"
