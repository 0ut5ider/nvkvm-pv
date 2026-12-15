#!/bin/bash
# ABOUTME: Alternate HEVC decode and verified CUDA reads with H.264 starts.
# ABOUTME: Keep each attempt and report watchdog and initialization failures separately.
set -euo pipefail
umask 077
cd "$(mktemp -d /var/tmp/mixed26.XXXXXX)"
echo "$PWD"
bad=0
for i in {1..56}; do
    if ((i%8==1)); then
        echo "decode $i $(date +%s.%N)"
        timeout -k 3 30 ffmpeg -nostdin -v error -c:v hevc_cuvid -i /opt/kf-perf-bench/assets/clip-1080p60-hevc.mkv -frames:v 60 -f md5 - | grep -Fx MD5=53132447d2baa09dca743913a0beadb9
        timeout -k 3 30 /var/tmp/kf-residency device 32 100 | grep -Fx 'pass=100 verified'
    fi
    rc=0
    start=$(date +%s.%N)
    timeout -k 4 40 ffmpeg -nostdin -hide_banner -v verbose -f lavfi -i testsrc2=size=1280x720:rate=60 -frames:v 1 -c:v h264_nvenc -preset p4 -f null - >"$i.log" 2>&1 || rc=$?
    echo "encode $i $start $(date +%s.%N) $rc" |tee -a results
    if ((rc)); then
        bad=$((bad+1))
        grep 'InitializeEncoder failed' "$i.log" || { tail -10 "$i.log"; exit "$rc"; }
    else
        grep -q '1 frames encoded; 1 packets muxed' "$i.log"
    fi
done
timeout 12 nvidia-smi --query-gpu=memory.free --format=csv,noheader |grep -Fx '2048 MiB'
echo "failures $bad"
test "$bad" == 0
