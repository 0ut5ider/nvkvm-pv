#!/bin/bash
# ABOUTME: Produce 96 independent three-second clips from one NVENC session.
# ABOUTME: Check each clip from its first frame and verify the total with CUVID.
set -euo pipefail
umask 077
cd "$(mktemp -d /var/tmp/nvsegments.XXXXXX)"
echo "$PWD"
date +%s.%N

timeout -k 4 300 ffmpeg -nostdin -hide_banner -nostats -v info \
    -f lavfi -i testsrc2=size=1280x720:rate=60 -frames:v 17280 \
    -c:v h264_nvenc -preset p4 -g 180 -b:v 5M \
    -f segment -segment_time 3 -reset_timestamps 1 \
    -segment_list list.ffconcat 'clip-%03d.mkv' >encode.log 2>&1 || {
        tail -25 encode.log
        exit 1
    }
date +%s.%N
clips=(clip-*.mkv)
[[ ${#clips[@]} == 96 ]]
for clip in "${clips[@]}"; do
    count=$(timeout 15 ffprobe -v error -select_streams v:0 -count_packets \
        -show_entries stream=nb_read_packets -of csv=p=0 "$clip")
    [[ $count == 180 ]] || { echo "$clip has $count packets"; exit 1; }
    timeout 15 ffmpeg -nostdin -v error -xerror -i "$clip" -frames:v 1 \
        -f framemd5 - | grep '^0,' >>first-frames
done
test "$(wc -l <first-frames)" = 96
echo '96 clips with 180 packets and a decodable first frame each'
timeout -k 4 240 ffmpeg -nostdin -v error -xerror -f concat -c:v h264_cuvid \
    -i list.ffconcat -fps_mode passthrough -pix_fmt yuv420p -f framemd5 frames
test "$(grep -c '^0,' frames)" = 17280
test "$(grep '^0,' frames | cut -d, -f6 | sort -u | wc -l)" -ge 17000
date +%s.%N
echo PASS
