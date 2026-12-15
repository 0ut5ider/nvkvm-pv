#!/bin/bash
# ABOUTME: Encode a moving 720p test pattern and decode it on NVIDIA hardware.
# ABOUTME: Require the expected frame count and reject a frozen output.
set -euo pipefail
cd "$(mktemp -d /var/tmp/video.XXXXXX)"
echo "$PWD"
date +%s.%N
timeout -k 4 150 ffmpeg -nostdin -hide_banner -nostats -v info -f lavfi -i testsrc2=size=1280x720:rate=60 -frames:v 1800 -c:v h264_nvenc -b:v 5M video.mkv
date +%s.%N
timeout -k 3 90 ffmpeg -nostdin -v error -xerror -c:v h264_cuvid -i video.mkv -pix_fmt yuv420p -f framemd5 frames
test "$(grep -c '^0,' frames)" = 1800
test "$(grep '^0,' frames | cut -d, -f6 | sort -u | wc -l)" -ge 1750
echo PASS
