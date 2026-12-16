# ABOUTME: Verify real Qwen answers during a three-guest desktop transfer.
# ABOUTME: Count complete generation jobs inside both capture and decode windows.
from pathlib import Path
import re
import sys

from capture_rates import LIBRARY, verify_transfer
from trial_exit import require_trial_exit


def check(trial):
    def read(name):
        return (trial / name).read_text()

    log = read("desktop.log")
    require_trial_exit(trial)
    if LIBRARY not in log:
        raise ValueError("incomplete desktop trial")
    stage, = [line for line in log.splitlines() if line.startswith("stage ")]
    _, mode, end, duration, presented, attached, captured = stage.split()
    seconds = float(duration)
    if mode != "live" or not 25 <= seconds < 26 or min(map(int, (presented, attached, captured))) <= 0:
        raise ValueError("invalid live sample")
    if int(re.search(r"^total live (\d+)$", log, re.M)[1]) < int(captured):
        raise ValueError("invalid sink count")
    verify_transfer(read, log, live_only=True)
    times = [int(line.split()[1]) / 1e9 for line in read("times").splitlines()]
    start = max(float(end) - seconds, times[0]) + 1
    stop = min(float(end), times[-1]) - 1
    complete = check_answers(read("peer.log"), 8, start, stop)
    print(f"8 correct answers, jobs {complete} inside both windows, {int(captured)/seconds:.2f} buffers/s")


def check_answers(peer, count, start, stop):
    jobs = re.split(r"^start (\d+) ([\d.]+)\n", peer, flags=re.M)
    if len(jobs) != 1 + 3 * count or not peer.rstrip().endswith("3072 MiB"):
        raise ValueError("missing generation jobs or GPU memory")
    expected = ", ".join(map(str, range(1, 501)))
    complete = []
    for i in range(count):
        index, begin, body = jobs[1+3*i:4+3*i]
        text, stats = body.split("\nend ")
        number, finish = stats.splitlines()[0].split()
        if index != number or int(index) != i+1 or float(begin) >= float(finish):
            raise ValueError("invalid job boundaries")
        if text.split("<|im_start|>assistant\n")[-1].strip() != expected:
            raise ValueError(f"wrong sequence in job {index}")
        if "offloaded 25/25 layers to GPU" not in stats or "CUDA0 model buffer" not in stats:
            raise ValueError("missing CUDA model")
        if start <= float(begin) < float(finish) <= stop:
            complete.append(index)
    if not complete:
        raise ValueError("no complete generation during streaming")
    return complete


if __name__ == "__main__":
    check(Path(sys.argv[1]))
