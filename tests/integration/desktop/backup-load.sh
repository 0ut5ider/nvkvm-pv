#!/bin/bash
# ABOUTME: Create a recovery marker and run HEVC and CUDA during a live backup.
# ABOUTME: Write the later marker after nine iterations and retain all results.
set -eu
[[ $# == 2 && $1 == --guest && $2 == "$(hostname)" && $2 == gpu-trial-9038 ]]
mkdir -m700 /var/tmp/native-proof
cd /var/tmp/native-proof
head -c 4194304 /dev/urandom >before
sha256sum before /var/tmp/kf-residency /opt/kf-perf-bench/assets/clip-1080p60-hevc.mkv >manifest
cat manifest
sync
date +%s.%N
cat >video.sh <<'MEDIA'
set -euo pipefail
cd /var/tmp/native-proof
test ! -e after
date +%s.%N
for i in {1..36}; do
  if [[ $i == 10 ]]; then
     date +%s.%N |tee after
     sync
  fi
  echo "iteration $i"
  timeout -k 3 30 ffmpeg -nostdin -v error -c:v hevc_cuvid -i /opt/kf-perf-bench/assets/clip-1080p60-hevc.mkv -frames:v 60 -f md5 - | grep -Fx MD5=53132447d2baa09dca743913a0beadb9
  /var/tmp/kf-residency device 32 100 |grep -Fx 'pass=100 verified'
  date +%s.%N
done
sha256sum -c manifest
MEDIA
setsid bash -c 'bash video.sh; echo $? >video.done' >video.log 2>&1 </dev/null & echo $!
