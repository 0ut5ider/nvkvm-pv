#!/bin/bash
# ABOUTME: Check that the quality comparison distinguishes correct and incorrect frames.
# ABOUTME: Use software MPEG-4 fixtures so this control can run without a GPU.
set -euCo pipefail
check=$(realpath "$(dirname "$0")/nvenc_quality.py")
work=$(mktemp -d)
echo "$work"
for trial in reference black short; do
    mkdir "$work/$trial"
    cd "$work/$trial"
    pattern=testsrc2=size=1920x1080:rate=60
    count=60
    case $trial in
        black) pattern=color=black:size=1920x1080:rate=60 ;;
        short) count=59 ;;
    esac
    ffmpeg -nostdin -n -v error -f lavfi -i "$pattern" -frames:v "$count" \
        -c:v mpeg4 -q:v 3 stream.mkv
    if python3 "$check" --seconds 1 >result 2>&1; then
        test "$trial" = reference
        grep 'frames 60' result
    else
        case $trial in
            black) grep 'bad frame 1:' result ;;
            short) grep 'unexpected frame count: 59' result ;;
            *) cat result; exit 1 ;;
        esac
    fi
done
