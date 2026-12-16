# ABOUTME: Match FFmpeg resource manager responses to the guest kernel trace.
# ABOUTME: Distinguish CPU unmaps from DMA maps by client and object handle.
from collections import defaultdict
import gzip
import json
from pathlib import Path
import sys
import tarfile

from encoder_wait import PREFIX, driver_calls, follow


def status(calls, index, records):
    name, _, command, returned, rc = calls[index]
    tid = name.rsplit("-", 1)[1]
    next_call = next(c[1] for c in calls[index+1:] if c[0] == name)
    candidates = [r for r in records if r[2:4] == [tid, command]
                  and returned - .000001 <= float(r[1]) < next_call]
    if rc or len(candidates) != 1:
        raise ValueError(f"cannot match {command} at {index+1}")
    return candidates[0]


def queue_positions(log, cpu, dma, returned, next_entry, cmd):
    """Match both snapshots to the issuing thread and its USERD allocation."""
    key = [dma[2], cpu[4], cpu[5]]
    lines = log.splitlines()
    for label, fields in (("CHANNEL", ["0"]), ("MAP", ["0"]), ("BOUND", ["4096", "0"])):
        if lines.count(" ".join([label, *key, *fields])) != 1:
            raise ValueError(f"missing or ambiguous {label} for USERD")
    pair = [line.split() for line in lines if line.startswith("FIFO ")
            and line.split()[3:6] == key]
    if len(pair) != 2 or [r[1] for r in pair] != ["map", "next"]:
        raise ValueError("missing queue snapshots")
    before, after = pair
    if before[6] != dma[3] or after[6] != cmd:
        raise ValueError("queue samples disagree with driver commands")
    if not returned - .000001 <= float(before[2]) <= float(after[2]) <= next_entry + .000001:
        raise ValueError("samples outside same-thread driver gap")
    put, get = map(int, before[7:])
    end_put, end_get = map(int, after[7:])
    return put, get, end_put, end_get


def page_changes(log, cpu, dma):
    """Check the second mapping independently of the reported queue positions."""
    key = [dma[2], cpu[4], cpu[5], dma[5]]
    records = [line.split() for line in log.splitlines()]
    if records.count(["PAGE", *key]) != 1:
        raise ValueError("missing or ambiguous system page")
    snapshots = [r for r in records if r[:1] == ["WORDS"] and r[2:6] == key]
    if [r[1] for r in snapshots] != ["map", "next"]:
        raise ValueError("missing system page snapshots")
    if snapshots[0][6:] != ["0", "0", "1024", "0"]:
        raise ValueError("expected zeroed system page")
    nonzero, changed, first, last = map(int, snapshots[1][6:])
    if nonzero != changed or not 0 <= changed <= 1024:
        raise ValueError("inconsistent change count")
    if changed == 0:
        if (first, last) != (1024, 0):
            raise ValueError("unexpected change offsets")
        return "unchanged"
    if not (0 <= first <= last < 1024 and changed <= last - first + 1):
        raise ValueError("invalid word range")
    if changed == 1 and first != last:
        raise ValueError("one changed word must have one offset")
    return f"{changed} changed, words {first}..{last}"


def inspect(trace, log, corrected, *, queue=False, page=False):
    calls = driver_calls(trace)
    commands = [c[2] for c in calls]
    tag = "RM89 " if corrected else "RM88 "
    records = [line.split() for line in log.splitlines() if line.startswith(tag)]
    sites = [i for i in range(len(PREFIX), len(calls))
             if commands[i-len(PREFIX):i] == PREFIX]
    if len(sites) != 2:
        raise ValueError(f"unexpected mapping sites {sites}")
    for i in sites:
        dma = status(calls, i-1, records)
        if dma[6:] != ["0", "4096", "110", "0"]:
            raise ValueError(f"unexpected DMA result {dma[6:]}")
        if corrected:
            allocation = status(calls, i-2, records)
            if allocation[4:6] != dma[4:6] or allocation[6:] != ["0", "4096", "1010", "3e"]:
                raise ValueError("allocation mismatch")
        cmd, other, wait = follow(calls, commands, i)
        if corrected:
            cpu = status(calls, i-6, records)
            if cpu[4] != dma[4] or cpu[5] == dma[5] or cpu[6:8] != ["0", "512"]:
                raise ValueError("unexpected CPU mapping")
            allocated = [r for r in records if r[3] == "c030462b" and r[4:6] == cpu[4:6]
                         and float(r[1]) < float(cpu[1])]
            if not allocated or allocated[-1][6] != "0" or allocated[-1][9] != "40":
                raise ValueError("expected local user memory")
            releases = [r for r in records if r[3] == "c020464f" and r[4:6] == cpu[4:6]
                        and float(r[1]) > float(dma[1])]
            if len(releases) != 1 or releases[0][6] != "0":
                raise ValueError("missing CPU unmap")
        if cmd == "c020464f":
            unmap = status(calls, i+len(other), records)
            if unmap[4] != dma[4] or unmap[5] == dma[5] or unmap[6] != "0":
                raise ValueError("unexpected unmap")
            if corrected and unmap[4:6] != cpu[4:6]:
                raise ValueError("different CPU object")
        if queue:
            counters = queue_positions(log, cpu, dma, calls[i-1][3], calls[i+len(other)][1], cmd)
            if page:
                yield i, cmd, counters, page_changes(log, cpu, dma), wait
            else:
                yield i, cmd, counters, wait
        else:
            yield i, cmd, wait


def replay(path):
    page = path.name.startswith("queue91")
    queue = page or path.name.startswith("queue90")
    corrected = queue or path.name.startswith("rm89")
    groups = defaultdict(list)
    with tarfile.open(path / "raw.tgz") as archive:
        def read(name):
            return archive.extractfile(name).read()

        results = read("results.jsonl").splitlines()
        errors = []
        for i, line in enumerate(results, 1):
            row = json.loads(line)
            log = read(f"{i}.log").decode()
            outcomes = {"pass": "1 frames encoded; 1 packets muxed",
                        "error10": "InitializeEncoder failed: out of memory (10)",
                        "error20": "InitializeEncoder failed: generic error (20)"}
            if row["i"] != i or [k for k, v in outcomes.items() if v in log] != [row["result"]]:
                raise ValueError(f"inconsistent outcome at {i}")
            if row["result"] != "pass":
                errors.append(row["result"])
            trace = gzip.decompress(read(f"{i}.trace.gz")).decode()
            for *key, wait in inspect(trace, log, corrected, queue=queue, page=page):
                groups[(row["result"], *key)].append(wait)
        if len(results) > 96 or not (len(results) == 96 or errors.count("error10") == 2 or len(errors) == 5):
            raise ValueError("incomplete series")
        if int(read("trial.done")) != int(bool(errors)):
            raise ValueError("status mismatch")
    for key, waits in groups.items():
        print(path.name, key, len(waits), f"{min(waits):.6f} to {max(waits):.6f} s")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        replay(Path(arg))
