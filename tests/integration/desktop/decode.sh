#!/bin/bash
# ABOUTME: Check hardware video decoding and CUDA readback on the third guest.
# ABOUTME: Require the digest from the reference HEVC clip on each pass.
set -euo pipefail
for i in {1..8}; do
 date +%s.%N
 timeout -k 3 30 ffmpeg -nostdin -v error -c:v hevc_cuvid -i /opt/kf-perf-bench/assets/clip-1080p60-hevc.mkv -frames:v 60 -f md5 - | grep -Fx MD5=53132447d2baa09dca743913a0beadb9
 /var/tmp/kf-residency device 32 100 | grep -Fx 'pass=100 verified'
 date +%s.%N
done
