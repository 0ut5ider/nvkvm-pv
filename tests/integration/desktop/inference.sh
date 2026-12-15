#!/bin/bash
# ABOUTME: Run Vulkan inference on the shared GPU with a local Qwen model.
# ABOUTME: Reject runs that do not use the selected Vulkan device.
set -euo pipefail
cd "${LLAMA_DIR:-/opt/kf-perf-bench/assets/llama-b8648}"
export LD_LIBRARY_PATH="$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
out=$(mktemp)
timeout -k 4 120 ./llama-bench -m "${MODEL:-../qwen.gguf}" -dev Vulkan0 -ngl 99 -p 32 -n 128 -r 4 2>&1 | tee "$out"
grep -q '0 = NVIDIA' "$out"
grep -q 'Vulkan0 .*pp32' "$out"
grep -q 'Vulkan0 .*tg128' "$out"
