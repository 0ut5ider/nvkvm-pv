#!/bin/bash
# ABOUTME: Run Vulkan or CUDA inference on the shared GPU with a local Qwen model.
# ABOUTME: Require both prompt processing and token generation on the selected device.
set -euo pipefail
device=${DEVICE:-Vulkan0}
case "$device" in
    Vulkan0) marker='0 = NVIDIA' ;;
    CUDA0)
        marker='Device 0: NVIDIA'
        if [[ -z ${LLAMA_DIR:-} ]]; then
            LLAMA_DIR=$HOME/.local/share/nvkvm/llama-b8648-cu128
            MODEL=${MODEL:-/opt/kf-perf-bench/assets/qwen.gguf}
        fi
        ;;
    *) echo "Expected Vulkan0 or CUDA0" >&2; exit 2 ;;
esac
cd "${LLAMA_DIR:-/opt/kf-perf-bench/assets/llama-b8648}"
export LD_LIBRARY_PATH="$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
out=$(mktemp)
timeout -k 4 120 ./llama-bench -v -m "${MODEL:-../qwen.gguf}" -dev "$device" -ngl 99 -p 32 -n 128 -r 4 2>&1 | tee "$out"
grep -Fq "$marker" "$out"
grep -Eq 'offloaded ([1-9][0-9]*)/\1 layers to GPU' "$out"
grep -Fq "$device model buffer size" "$out"
grep -q "$device .*pp32" "$out"
grep -q "$device .*tg128" "$out"
