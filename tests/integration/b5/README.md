# Three-guest endurance check

Use three disposable Debian guests on the RTX 3080. The graphics guest
needs the EGL and OpenCL probes from the compatibility suite. The compute
and prefetch guests need the residency probe. Use the same driver build
on all three. The controller uses the trial guest agent helper, which
accepts the guest ID and reads a Bash script from standard input.

Run from the host directory that contains the guest sockets. Each role
takes the directory and the guest ID. Use a fresh output directory.

```sh
python3 endurance.py --agent ../agent.py --version "$SRCVERSION" \
  --graphics . 9024 --prefetch . 9030 --compute cold26 9038 \
  --out smoke --seconds 60
```

For the separate Phase C video test, replace `--prefetch` with `--video`.
That guest also needs FFmpeg and the HEVC reference clip.

Use 7200 seconds after the smoke check. Check the results before the
43200 second run. The controller writes the output for every round to
`results.jsonl`. Each slab sample lists the cache name, active objects
and object size in bytes. Compare active counts within each cache over
time. Review the serial logs for faults even if the final check passes.
A missing `result.done` means the run did not finish.

Run `python3 -B -m unittest discover -s tests/integration/b5` from the
repository root to check the result parser.

Run `python3 nvml_cycles.py` inside a disposable single-GPU guest to
exercise 9,000 NVIDIA Management Library initialization and shutdown
cycles. Start with a fresh QEMU process. Record the QEMU build and the
last successful cycle. Verify CUDA readback after the loop.
