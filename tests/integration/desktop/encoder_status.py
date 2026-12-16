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


def inspect(trace, log, corrected):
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
        yield i, cmd, wait


def replay(path):
    corrected = path.name.startswith("rm89")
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
            for position, cmd, wait in inspect(trace, log, corrected):
                groups[row["result"], position, cmd].append(wait)
        if len(results) > 96 or not (len(results) == 96 or errors.count("error10") == 2 or len(errors) == 5):
            raise ValueError("incomplete series")
        if int(read("trial.done")) != int(bool(errors)):
            raise ValueError("status mismatch")
    for key, waits in groups.items():
        print(path.name, key, len(waits), f"{min(waits):.6f} to {max(waits):.6f} s")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        replay(Path(arg))
