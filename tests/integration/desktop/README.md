# Three shared GPU guests on Debian 13

Use disposable guests. Start one script per guest together and retain each
exit code and log. The scripts do not provision a guest or modify its
system settings. They keep captures and logs on disk.

* For the Warzone 2100 test, use the GNOME guest with bubblewrap,
  Python 3 and the game dependencies. Extract the Debian 13 packages
  warzone2100, warzone2100-data, libphysfs1 and libminiupnpc18 with
  `dpkg-deb -x` into one empty directory. From that directory run
  `dbus-run-session -- bash /path/to/warzone.sh` as a regular user
  with video and render access. The script starts its own GNOME shell
  and runs the game without networking. It requests termination after
  30 seconds and checks the shutdown log. It counts Wayland commits
  with a newly attached buffer from seconds 5 to 25 after the first
  such commit. These counts do
  not establish display rate or input latency. Set `WZ_BACKEND=vulkan`
  to test Vulkan instead of OpenGL ES. Before launching the VM,
  verify that QEMU can open the NVIDIA modeset device (195,254)
  in its launch namespace. Loading the module alone did not create
  the device on pve01. A missing device can leave Vulkan compute
  working while Wayland presentation fails.

* Run `bash wayland.sh` on the desktop guest. Install Weston 14, FFmpeg,
  Python 3, glmark2-es2-wayland, libegl1, libegl-nvidia0, nvidia-egl-icd,
  libnvidia-egl-gbm1 and Debian libnvidia-egl-wayland1. The script selects
  the version 1 external platform explicitly. Set W and H to change the
  1920 by 1080 default. The private Weston instance enables the capture
  protocol. Test only trusted applications. The root test on pve01 is
  diagnostic. Ordinary user support is still under investigation.
* Run `dbus-run-session -- bash gnome.sh` as a user with video and render
  group access. Install GNOME Shell, gnome-screenshot, glmark2-es2-wayland,
  FFmpeg, Python 3 and the NVIDIA EGL, GBM and Wayland 2 libraries.
  This test starts a private headless GNOME Shell with a 1080p virtual
  monitor. It checks the renderer and compares three screenshots.
  It does not exercise a display manager or a remote desktop client.
* Run `dbus-run-session -- bash pacing.sh` with GNOME and the Weston
  sample clients. It runs a synchronized GL animation and measures
  presentation intervals on a separate shared-memory surface from
  seconds 1 through 14. The slowest percent rate is the reciprocal of
  the mean of the longest 1% of intervals. It does not measure the
  frame rate of the GL window or input latency.
* Run `dbus-run-session -- bash rdp-input.sh` as a normal user in a
  disposable desktop guest. Add Weston with the RDP backend and
  weston-eventdemo, XWayland, mesa-utils, xwininfo, xfreerdp3,
  OpenSSL, iproute2, python3-dbus and libXtst to the GNOME setup.
  The test uses a private GNOME display, a temporary certificate and
  port 3393 on IPv4 loopback. It enables the clipboard channel in that
  session. It checks pointer movement, a focus click and keyboard events
  before and after reconnecting to the same application. It also
  checks that the port closes. Keep the printed
  directory private because it contains the test certificate key.
* To measure a remote desktop session, use a dedicated 1280 by 720
  Xvfb display on the client. Run FreeRDP there at the same resolution.
  After the client connects, run `python3 rdp_colors.py` in the remote
  Wayland session with Python GObject bindings and GTK 3. Check that
  the window fills the remote display. Focus the FreeRDP window on
  the client, then run `python3 rdp_response.py` on that Xvfb display
  with xdotool and Pillow built with XCB. The script clicks the window
  and sends 30 spaces. Keep other windows off this display. The script
  saves unexpected.png on timeout. Verify 30 key events in the guest
  log. Times include key injection and screen capture on the client.
* For a motion test, run `bash /path/to/rdp-motion.sh` from an empty
  private directory as a normal user in the guest. Install Weston,
  OpenSSL, iproute2 and vkcube. Keep the generated key private.
  Forward the loopback listener on port 3393 to the client. Pin the
  certificate digest from `finger` in FreeRDP on the dedicated display
  above. Use TLS and the clipboard channel. Leave the pointer still.
  Run `python3 rdp_motion.py` in an empty client directory with Pillow.
  When `ready` appears, record client Unix seconds with `date +%s.%N`
  immediately before creating the guest file `launch`. Start 17 seconds
  of compute on both peers at second 15. Check the guest pause times
  and peer logs against the sampling windows before interpreting
  `python3 rdp_motion_report.py "$timestamp" changes.tsv`. The report
  counts samples with at least 100 pixels changing by eight or more
  grayscale levels below the top 80 rows. Multiple frames between
  samples can count as one change. Partial updates can count separately.
* For Warzone 2100, use the same private connection with a dedicated
  1920 by 1080 Xvfb screen and a focused FreeRDP window of that size.
  Start the server with `bash /path/to/rdp-motion.sh --warzone /path/to/extracted-game`.
  Keep warzone.sh beside the server script. Run `python3 rdp_game.py`
  on the client with xdotool and Pillow. It sends Escape to the focused
  window and records 47 seconds of grayscale samples (allow 400 MiB).
  Use a fresh client directory. Create the guest launch marker when
  the client reports ready and start both peer jobs as above.
  Run `python3 rdp_game_report.py` from that client directory.
  Verify the peer timestamps span all six middle keys and responses.
  The report times the first of three consecutive samples matching
  both the menu and the pause banner. It reports the startup key
  separately. The patches depend on the CAM_1A starting view in
  Debian 4.5.5deb-1 at default scale. Keep the camera still.
  A timing includes key injection and screen capture on the client.
* Build the native OpenGL control with libegl-dev and libgl-dev using
  `cc -O2 -Wall -Wextra -Werror gl_pixels.c -o gl_pixels -lEGL -lGL`.
  Run `__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json ./gl_pixels`
  as a desktop user on a guest with one NVIDIA EGL device. Expect 32/32
  direct reads and 32/32 reads through a pixel pack buffer. The test
  then draws a red triangle on blue, mirrors it and checks 32512 pixels
  across both frames. It excludes the diagonal where pixel centres lie
  on the edge. This checks offscreen rendering only.
* Run `dbus-run-session -- bash chromium.sh` only in a disconnected
  disposable guest with the GNOME dependencies, Chromium, procps,
  XWayland and mesa-utils. This diagnostic uses a fresh profile and
  a local WebGL 2 page with Vulkan presentation enabled. Check that the
  modeset node is available before launching the VM. The test checks
  30 readbacks, two screen colors and
  the GPU process seccomp mode. Mode 2 alone cannot certify a sandbox.
  Chromium 156 currently fails this check on 9024. Keep this configuration
  out of general browsing.
* Run `dbus-run-session -- bash freecad.sh` with the GNOME dependencies,
  FreeCAD 1.0, XWayland, mesa-utils and NVIDIA GLX. This checks a solid
  with a through hole, resizes the window and saves two views. The test
  uses the Qt X11 backend because native Wayland aborted in Coin on 9024.
* Run `bash inference.sh` with the llama.cpp b8648 Vulkan binaries and
  Qwen model. Set LLAMA_DIR and MODEL for other absolute paths. On our
  595.91.07 image the Vulkan loader also required the NVIDIA EGL vendor
  installation. For the tested RTX 3080 CUDA build, run the following
  commands as the benchmark user from this directory. Supply absolute
  paths to the b8648 build and the unpacked NVIDIA Python packages
  (nvidia-cublas-cu12 12.8.4.1 and nvidia-cuda-runtime-cu12 12.8.90).

  ```sh
  bash install-inference.sh --bin /path/to/build128/bin --nvidia /path/to/site-packages/nvidia
  DEVICE=CUDA0 bash inference.sh
  ```

  The installer checks the exact lab binaries against inference.sha256
  and copies about 890 MiB to ~/.local/share/nvkvm/llama-b8648-cu128.
  A second run verifies the installed files. The default model is
  /opt/kf-perf-bench/assets/qwen.gguf. The system CUDA libraries stay
  unchanged. For another build, set DEVICE=CUDA0, point LLAMA_DIR at a CUDA
  build of llama-bench and set MODEL to the absolute Qwen path. Make
  the CUDA runtime and cuBLAS libraries available to the loader.
  This benchmark does not verify generated answers.
* Run `bash decode.sh` with the reference HEVC clip and kf-residency
  at the paths in the script. It checks all eight frame digests and
  CUDA readbacks. It does not exercise NVENC.
* Run `bash mixed-video.sh` on the 2048 MiB guest with the same assets
  and H.264 NVENC. Each of seven rounds verifies a 60-frame HEVC
  digest and 100 CUDA readbacks before eight one-frame encoder starts.
  The script records initialization errors and returns a failure
  after the last round. A watchdog timeout or unexpected error stops
  the run immediately. Each accepted start must produce one packet.
  The last check requires 2048 MiB free. Keep other GPU applications
  on the peer guests for this test.
* Run `bash encode.sh` to encode 1800 synthetic frames with NVENC and
  decode the output with CUVID. This checks frame count and motion.
* To test an established encoder while a peer starts new sessions,
  run `python3 /path/to/nvenc_live.py --seconds 180` in a new private
  directory with at least 500 MiB free. It paces a 1080p60 pattern
  through H.264 NVENC, records packet reports and checks the decoded
  timestamps. After packets.tsv begins growing, run
  `python3 -u /path/to/nvenc_peer.py` from an empty directory on the
  other guest. This launches 100 one-frame H.264 jobs without retries
  and returns failure if any job fails. Keep nvenc_start.py next to
  nvenc_peer.py. Save the console output from both commands.
  Retain the peer timestamps and measure guest clock offsets to
  establish overlap. The reported gaps include pipe and scheduling
  delays. They do not measure network delivery. FFmpeg may catch
  up after initialization, so exclude startup in steady rate estimates.
  After the encoder exits, run `python3 /path/to/nvenc_quality.py --seconds 180`
  there. It requires all 10800 decoded frames to match the generated
  source at 25 dB average peak signal-to-noise ratio or higher per frame.
  This detects gross corruption. Run `bash quality-control.sh` with
  software MPEG-4 support to test the checker without a GPU.
* Run `python3 nvenc_start.py` in a single-GPU Linux guest with
  FFmpeg 7.1, H.264 NVENC and CUDA upload support. Use `--blocks 1`
  for four starts. Each block switches between system memory, CUDA,
  CUDA and system memory for a one-frame H.264 encode. With
  `--compare codec` the block uses H.264, HEVC, HEVC and H.264
  with system-memory input throughout. The default runs
  24 blocks. The test fails on any initialization error, unexpected
  output or 40-second timeout. It retains per-process logs and samples
  in the printed directory. Each sample gives elapsed seconds, the
  stage inferred from FFmpeg logs, TX, RX and event interrupt deltas,
  then thread IDs, names, states, kernel wait channels and CPU ticks.
  Each result reports the child's user CPU seconds and time from the
  first observed packet summary to process exit. The latter reads
  `unobserved` if no sample saw that summary before exit. Polling
  every 100 ms limits timing precision.
  Interrupt counts include other users of the same virtual GPU.
  The test checks packet production. Use encode.sh for decoded content.
* Run `python3 nvenc_retry.py --jobs 320` to measure recovery on
  replayable 720p H.264 input. The test retries once in a new FFmpeg
  process for initialization error 20 with no output. The optional
  `--low-latency` mode selects P4 at 6 Mbit/s with no B frames and
  zero encoder delay. It also permits one retry for initialization
  error 10 when the process ran for at least ten seconds and produced
  no output. This time threshold is a heuristic. The test stops on
  a subprocess timeout, other errors, partial output or failed verification.
  Each completed job must decode exactly 60 frames with at least 25 dB
  average peak signal-to-noise ratio per frame against the generated
  source. This threshold screens for gross corruption. Each attempt
  prints a JSON record. Count first-attempt failures even on exit zero.
  This experiment does not change the driver or retry live streams.
  Run `python3 -B -m unittest discover -s tests/integration/desktop`
  from the repository root to test retry boundaries without a GPU.
* Run `bash encode-segments.sh` with FFmpeg and ffprobe to test a
  continuous recording split into 96 three-second Matroska files.
  It checks packet counts, decodes the first frame of each file
  independently and checks 17280 frames with CUVID across the list.
  This exercises one encoder start. It cannot qualify repeated starts.
  Keep at least 300 MiB free in /var/tmp for the files and checksums.
* Run `dbus-run-session -- bash obs.sh` with the same GNOME packages
  and OBS Studio 30. Start OBS with an empty profile once first. The test
  reads the default Untitled scene and uses a private configuration.
  It records a local media source, stops recording with the OBS timer
  and closes the UI with a timeout. It rejects encoder retries. Inspect
  the log for skipped frames even when the file passes the decode check.
* Run `python3 torch_model.py --mib 3072` with CUDA PyTorch 2.8.0 and
  the actual guest limit. Check free memory with nvidia-smi before
  and after the process. The script compares CPU and GPU output and
  checks live allocations against the first completed model run.
  For timing comparisons, start a fresh process for each configuration.
  Run the default first. Add `--sync-each` to measure a GPU wait after
  each pass. Keep that flag and add `--empty-each` to release unused
  blocks after each wait. For a separate uncached control, set
  `PYTORCH_NO_CUDA_MEMORY_CACHING=1` for one process with `--sync-each`
  alone. Repeat in reverse order. Compare median times for 500 passes.
  Leave caching enabled for normal inference. Uncached runs can report
  zero allocated bytes even while the model uses GPU memory.

For an independent CUDA render run `BLENDER=/path/to/blender bash blender.sh`
as a normal user. Upstream Blender 4.3.2 ships CUDA kernels for the 3080.
The Debian build we tested did not include those kernels or a compiler.

## Live backup of the disposable media guest

Use a fresh gpu-trial-9038 image with the decode test assets. The guest
needs a working agent and a disk managed by Proxmox. A disk added only
through QEMU arguments can be missing from a vzdump archive.

1. In the guest run `bash backup-load.sh --guest gpu-trial-9038`.
   Save the SHA-256 printed for `before` outside the VM.
2. Start a snapshot backup immediately. Verify that vzdump includes
   the disk and completes the snapshot before iteration 10 writes
   `after`. Compare the freeze and thaw times with the guest log if
   the clocks agree. A late snapshot invalidates the timing test.
3. Wait for both the archive and `/var/tmp/native-proof/video.done`.
   Run `bash backup-proof.sh --source SHA256` with the saved digest.
4. Restore the archive under an unused ID on separate storage. Check
   its GPU arguments and disk path. Shut down the source to release its
   GPU allocation before starting the restored VM.
5. Run `bash backup-proof.sh --restored SHA256` on the recovered system
   with the same digest. Repeat `bash decode.sh` to check video output.

The check covers two file markers, asset checksums and device access.
It does not restore a running GPU context. The scripts retain the
test directory and refuse to prepare it twice.

## Clean Debian 13 guest

Use a disposable amd64 guest with no physical GPU. The following procedure
covers one kernel. Start without the virtual GPU. Use a source archive
that matches the host build. Copy it to the guest and unpack it there.
Run the commands as root from the source directory.

1. Configure the Debian main and security repositories. Install the build
   and graphics dependencies for the running kernel.

   ```sh
   apt-get update --error-on=any
   apt-get install --no-install-recommends build-essential "linux-headers-$(uname -r)" libegl1 libegl-mesa0 libgl1 vulkan-tools
   ```

2. Mount the trusted NVIDIA Debian 13 local package repository at
   /mnt/deps/repo. The example assumes the host uses 595.91.07. Check
   the key against your trusted copy before using it. Use a temporary
   source list for this transaction.

   ```sh
   repo=/mnt/deps/repo
   source_list=$(mktemp --suffix=.list)
   echo 'deb https://deb.debian.org/debian trixie main' >>"$source_list"
   echo 'deb https://deb.debian.org/debian-security trixie-security main' >>"$source_list"
   echo "deb [signed-by=$repo/nvidia-driver-local-BCC8709F-keyring.gpg] file:$repo /" >>"$source_list"
   apt-get -o Dir::Etc::sourcelist="$source_list" -o Dir::Etc::sourceparts=- update --error-on=any
   apt-get -o Dir::Etc::sourcelist="$source_list" -o Dir::Etc::sourceparts=- install --no-remove --no-install-recommends \
     nvidia-driver-cuda libcuda1 nvidia-vulkan-icd nvidia-egl-icd
   ```

   Check the transaction before accepting. Exclude native DKMS modules.
   The nvidia-driver-cuda package supplies nvidia-smi in this release.
   Confirm that /etc/modprobe.d/nvidia.conf blacklists nouveau.

3. For automatic kernel rebuilds, follow the [DKMS package instructions](../../../packaging/guest/README.md)
   after step 2. Use only one installation method. For a manual build,
   shut down the guest. Detach the repository and attach the virtual
   GPU pair with a pool reservation. Boot the guest. From the source
   directory run the installer and compile the CUDA readback test.

   ```sh
   bash scripts/install_debian_guest.sh --kernel "$(uname -r)"
   cc -Wall -O2 tests/integration/cumemalloc_test.c -ldl -o /root/readback
   ```

   The installer saves the original initramfs in the printed work
   directory, excludes native modules and updates the initramfs.

4. Reboot. Check automatic loading before running any GPU client.

   ```sh
   cat /sys/module/nvkvm_guest/srcversion
   nvidia-smi --query-gpu=name,driver_version,memory.free --format=csv
   vulkaninfo --summary
   /root/readback
   ```

   Confirm the expected source version, GPU, driver and assigned memory.
   Vulkan must list the NVIDIA device. The readback must report PASS.
   Discard the trial overlay to revert guest changes.

### Check the captured GNOME stream results

Run `python3 stream_report.py /path/to/evidence/phase-c/stream72` from
this directory. It checks the recorded digests, frame counts, motion
and concurrent CUDA interval for e2 and e3. It reads saved summaries
and does not require running guests.

### Isolate Vulkan frame stalls on a private desktop

Run as a non-root guest user with access to the render node. Use a
separate D-Bus session for each command. The probe starts headless
GNOME, PipeWire and WirePlumber. It needs vkcube, Python D-Bus, the
GStreamer Python bindings and the PipeWire GStreamer plugin.

```sh
dbus-run-session -- bash presentation.sh 2
dbus-run-session -- bash presentation.sh 1
dbus-run-session -- bash presentation.sh 2 --animate
```

Mode 2 uses FIFO and mode 1 uses mailbox. The last run also starts
weston-presentation-shm to request repaints independently of vkcube.
Compare the cumulative buffer attachment counts before, during and
after capture. Divide the byte count by 1,382,400 for the number of
720p NV12 frames in the ten-second capture window. Neither count proves
that the cube moved. The script prints its private scratch directory.
Allow space for the Wayland trace, especially in mailbox mode.

### Compare native and fallback FIFO presentation

Use only a disposable guest and the private GNOME session above.
Install GCC, libwayland-dev and FFmpeg. Run the same Vulkan FIFO mode
with and without the compositor advertising wp_fifo_manager_v1.

```sh
for arm in off on on off; do
    TEST_FIFO="$arm" dbus-run-session -- bash presentation.sh 2 || break
done
```

Both arms load the same test library in the headless compositor.
The off arm withdraws the FIFO global before clients connect. The
script checks the registry and barrier counts in the client trace.
It hashes the central 800 by 480 pixels of each captured image. For
these runs the byte count is derived from complete frame records.
Other desktop changes can affect the hashes. Use the submission
samples as a separate check. Do not load this fixture in a login
session or install it system-wide.

To isolate commit timing, keep FIFO active and compare
`TEST_FIFO=on` with `TEST_FIFO=no-timing`. Both runs must record FIFO
barrier requests. Only the on run must record commit timestamps.
The off arm above can suppress both requests, so it cannot isolate
the effect of FIFO barriers. These checks target the NVIDIA guest
with GNOME 48.7 and require both protocols in the default session.

### Compare two Mutter builds with native timing

Use an absolute path to a private directory containing only the test
libmutter-16.so.0. Keep the guest's normal GNOME Shell and matching
Clutter and Cogl libraries. Run this command in a disposable Debian 13
desktop guest with FFmpeg installed.

```sh
TEST_MUTTER_DIR=/absolute/path/to/build dbus-run-session -- bash presentation.sh 2
```

The script sets the library path only for the private GNOME process
and its children. It checks the mapped file, prints its SHA-256 and
requires both FIFO barriers and commit timestamps in the client trace.
The script rejects simultaneous TEST_FIFO and TEST_MUTTER_DIR settings.
Compare the original build, the candidate twice and the original again.
The command checks protocol use. Inspect frame counts and attachment
gaps separately to decide whether the candidate improves motion.

### Replay the three-guest Mutter streaming comparison

Run `python3 stream_gaps.py /path/to/evidence/phase-c/live77/[bp]77[ab]`
from this directory. The checker pins the two mutter76 library digests.
It requires native protocol requests, matching transport hashes, ordered
720p decoder output and a verified CUDA interval covering the capture
and receiver timestamps. It uses guest wall clocks to check overlap.
It measures decoder report gaps on the receiver's monotonic clock.
These gaps exclude startup and the time after the last decoded frame.
They include FFmpeg processing, hashing and pipe scheduling. They do
not measure input latency or screen refresh.

### Test Vulkan client shutdown

Run `TEST_MUTTER_DIR=/absolute/path/to/build dbus-run-session -- bash presentation.sh 2 --exit-test`.
Use a private directory as in the comparison above. This mode keeps
one headless shell alive without starting a screen capture. Six clients
exit after 90 frames and six receive SIGTERM during rendering. The
script requires NVIDIA rendering, FIFO barriers, commit timestamps,
the expected client exit status and a live shell. It fails if the
shell logged a buffer damage assertion. The live column counts new
assertions up to the last check before termination, or one second
after launch for a finite run. The end column counts later assertions
through the half-second observation period after exit.

Replay the combined Mutter changes with
`python3 stream_gaps.py /path/to/evidence/phase-c/live79/[sq]79[ab]`.
This series also checks the complete shell log for buffer damage
assertions. The direct pipeline converts on the capture thread.
The queued pipeline uses a two-buffer GStreamer queue immediately
before videoconvert. Both paths send the same NV12 format to FFmpeg.
The printed rate includes startup and shutdown. Compare the counts
over the fixed 20-second capture window separately.

### Compare capture rates with two virtual display timings

Run `python3 capture_rates.py /path/to/evidence/phase-c/stage80/[cdef]`.
The checker validates CUDA overlap, the reported display refresh interval,
the negotiated capture caps and the recorded stage sequence. The idle
row measures a rendering client before screen capture starts. Raw counts
BGRx buffers before color conversion. NV12 counts buffers after conversion.
The probe uses a GStreamer sink that discards frames. It measures throughput
and cannot check image content. Each capture uses a new Mutter session.

Use `python3 stream_gaps.py /path/to/evidence/phase-c/live80/h80[ab]`
to check the corresponding three-guest transfers. This checker also
compares the requested refresh rate with the Wayland presentation trace.

Replay pipe81 with `python3 capture_rates.py /path/to/evidence/phase-c/pipe81/[abef]`.
Trial c failed during encoder startup. Its dependent trial d did not run.
These 120 Hz tests use a three-second warmup and a seven-second sample.
The sink stage discards NV12 buffers. The pipe stage sends them through
a 64 KiB pipe to FFmpeg with stream copy and a null output. The encode
and large stages write H.264 transport streams with 64 KiB and 1 MiB
pipes respectively. The preset runs use a 64 KiB pipe. In p4d2, for
example, p4 selects the NVENC preset and d2 sets the FFmpeg encoder
delay option to 2. All encoding runs use low latency tuning, no B frames
and a 6 Mbit/s target. The checker compares the entire recording's
decoded count with the final sink counter. The displayed rate uses
only the measured window and excludes startup and drain.

Replay sched82 with `python3 capture_rates.py /path/to/evidence/phase-c/sched82/[ab]82`.
The checker reads decode-check for sender counts and file hashes.
It checks both transfers and the live receiver's distinct frame count.
The receiver rate includes buffered output and excludes startup before
the first frame hash. The host wait estimate averages two virtual CPUs
over the middle of each sample. Guest busy time covers the full sample.

Run `python3 generation_stream.py /path/to/evidence/phase-c/generate83/b83`.
The checker requires eight complete answers and at least one entire
inference job during both capture and decoding. It compares the ordered
frame hashes from software decoding on the sender and CUVID on the
receiver. Identical pictures can recur in the rotating cube scene.

Replay the guest memory samples from the workspace with the following
command in this directory. Set EVIDENCE to the absolute phase-c evidence
directory. The checker uses local FFmpeg to decode each output and
reports failed starts separately. A successful replay only confirms
the recorded outcomes. The enc86d workload itself failed on start 46.

```sh
for series in enc84 enc85 enc86d enc86m; do
    python3 encoder_memory.py "$EVIDENCE/$series" || exit 1
done
```

Run `python3 encoder_wait.py "$EVIDENCE/events54" "$EVIDENCE/enc87d" "$EVIDENCE/enc87m"`
to replay the driver calls for NVENC errors 10 and 20. Each row groups
the FFmpeg outcome, mapping position in the saved trace, next command
on the same thread and intervening commands on other threads. Times
start at the mapping syscall return. The earlier archive contains a
short window. The two full traces per workload comparison include
two matching sites per start. Count starts once per site.

Run `python3 -B encoder_status.py "$EVIDENCE"/rm{88,89}{d,m}` in Bash.
The checker compares resource manager responses and kernel traces for
both DMA mapping sites. Only rm89 includes validated allocation and
CPU mapping records. A successful replay verifies the measurements.
The underlying rm88d and rm89m encoder tests failed.

Use `python3 -B encoder_status.py "$EVIDENCE"/queue90{d,m}` in Bash
to replay the guest queue observations. The four counters show GPPut
and GPGet after mapping, then GPPut and GPGet before the next ioctl
on that thread. The checker verifies the channel binding and time
window. It reports the observed values even when encoding failed.
Run `python3 -B -m unittest test_encoder_status` for the matching tests.

Use `python3 -B encoder_status.py "$EVIDENCE"/queue91{d,m}` to compare
queue positions with changes in the associated system page. Word
offsets start at zero and use 32-bit units. The checker validates
the thread and object identities, the initial zero state and the
change counts. It reports an unchanged page as an observation.
The media series stopped at its second encoder failure.

Run `python3 -B encoder_session.py "$EVIDENCE/session92"` to compare
each guest encode with the host's NVIDIA Management Library samples.
The Boolean field reports whether any host sample had a positive FPS
value. The two rows per group cover the two queue sites in the same
jobs. Do not sum their counts. The host span starts at the end of the
first active sample and ends at the start of the last active sample.
The guest wait uses its own monotonic clock. Zero FPS samples alone
cannot identify a failed start.

Run `python3 -B stream_join.py "$EVIDENCE/join95/a95"` and repeat
with b95. The receiver launches a new CUVID process for each interval
on the private UDP link. Each row gives the receiver index, the first
and last matching source frames (zero-based, inclusive), and elapsed
milliseconds from launching the receiver to the first decoded hash.
Exclude index zero from reconnect times because that listener starts
before GNOME. The checker requires one continuous source match per
interval and a gap between them. It also checks Qwen answers and
identifies jobs within the overall receiver span including downtime.
The launch scripts and logs are in the corresponding trial directory.

Run `python3 -B stream_input.py "$EVIDENCE/input96/b96"` to replay
the six interactive viewer sessions. The checker compares the input
log, Wayland events, GTK colors and receiver crops. Both timing
measurements use the receiver monotonic clock. The trial directory
contains the sender and receiver scripts. The first attempt in a96
failed before the application received its first space.

Replay the receiver timing comparison with the same checker.

```sh
for trial in input96/b96 delay97/a97 delay97/b97 delay97/c97 delay97/d97
do
    python3 -B stream_input.py "$EVIDENCE/$trial" || exit 1
done
```

For the private H.264 test use the receiver in delay97/d97/receive.sh.
It sets `-probesize 8192 -analyzeduration 1 -f mpegts -flags low_delay
-c:v h264_cuvid` before the UDP input. Frame offsets exclude the first
input per session. Millisecond measurements include all inputs.

Replay the direct FreeRDP tests with `python3 -B rdp_rejoin.py
"$EVIDENCE/rdp98/e98" 2` and repeat with f98 and 3. The second argument
is the expected number of connections. The checker verifies Wayland
input on each seat, application state, client responses and Qwen output.
The Xwayland fallback uses software rendering. The server and client
scripts in each trial are for the isolated link only.

For Warzone 2100 at 1080p, run
`python3 -B rdp_game_rejoin.py "$EVIDENCE/rdp99/b99"` and repeat
with d99. The client records the menu and banner luminance in three
events files. The checker compares those readings with the calibrated
CAM_1A thresholds and checks the game log for Vulkan selection, focus,
key delivery and surface commits. The a99 startup trial and c99
keyboard-only control should fail. The client script in each evidence
directory uses a dedicated virtual display. Its focus click could
activate a control on a different screen. Do not automate that click
on a user's desktop.

### GTK Wayland seat recovery

Apply `gtk-wayland-seat.patch` with `patch -F0 -p1` in a fresh Debian
gtk+3.0 3.24.49-3 or gtk4 4.18.6+ds-2 source tree. Use an isolated
build. Enable `-Dbroadway_backend=true` for GTK 3 to match Debian.
The trial uses a private directory with libgdk-3.so.0 for GTK 3 or
libgtk-4.so.1 for GTK 4. Set LD_LIBRARY_PATH for the application only.
The GTK 4 trial runs rdp_gtk4.py with GSK_RENDERER=vulkan,
GDK_DEBUG=vulkan and the NVIDIA Vulkan driver manifest.

Run `python3 -B rdp_rejoin.py "$EVIDENCE/gtk100/d100" 3` and repeat
for b100 and f100. The stock GTK 4 control e100 lost input after
disconnect. See the trial directories for the client and server
commands. Use only the isolated link and a dedicated test display.

### Stereo audio over FreeRDP

This test uses the isolated GTK 4 Vulkan desktop and one connected
viewer at a time. Apply `weston-audio.patch` with `patch -F0 -p1` to
Debian Weston 14.0.2-1. Copy `trial-sound.c` into frontend before
building libexec_weston with FreeRDP 3.15 server headers. Use the
guest's module directory (`--libdir=lib/x86_64-linux-gnu`) and select
the private library with LD_LIBRARY_PATH for Weston alone.

The test frontend reads playback.fifo in its private working directory.
Create it with mode 0600 before launching Weston. Feed stereo signed
16-bit little-endian PCM at 48 kHz from the test sink monitor. The
frontend needs a client that accepts this format through RDPSND Wave2.
Use only the isolated test link. Multiple viewers would compete for
one FIFO. Do not use a shared desktop's audio source.

Run `python3 -B rdp_sound.py "$EVIDENCE/audio101/h101"` and repeat with
i101. Each trial directory contains the server, client and capture
commands. The checker tests input recovery, renderer, CUDA answers and
both ends of the stereo stream. It measures energy at 440 Hz on the
left and 880 Hz on the right in 100 ms windows. It also checks for
internal runs of at least 10 ms of digital silence across both channels.
The first and last silence intervals are outside this gap check.

### Measure sound relative to picture

Run `python3 -B rdp_sync.py "$EVIDENCE/av102/f102"` from this directory.
Each trial from b102 onward includes the stimulus (colors.py), desktop
setup (server.sh), viewer commands (run), receiver (monitor.py) and
screen probe (measure.py). Use fresh guest paths and the current test
certificate fingerprint for a new run.

The checker expects eight verified Qwen answers and three connections
with 30 alternating clicks and keys each. Each input changes the color
and swaps the louder stereo channel. Positive delays mean the receiver
read the changed audio after it detected the color. Inspect the reported
gaps separately. Timing checks can pass with gaps in playback.

## Stable Diffusion 1.5 on the inference guest

Use a private ComfyUI v0.3.60 installation with CUDA PyTorch 2.8.0,
torchvision 0.23.0 and torchaudio 2.8.0. See the local trial files in
`evidence/phase-c/comfy104` for the dependency list and build logs.
The trial used the half precision checkpoint
`Comfy-Org/stable-diffusion-v1-5-archive` at revision
`9cfd069101959ca3828bf9c04a4419870832b74f`. Verify SHA-256
`e9476a13728cd75d8279f6ec8bad753a66a1957ca375a1464dc63b37db6e3916`
for `v1-5-pruned-emaonly-fp16.safetensors`. Expose it as
`models/checkpoints/sd15.safetensors` under the installation.

1. Record free GPU memory. Start a fresh server as the test user with
   `python3 main.py --lowvram --disable-all-custom-nodes --disable-api-nodes --disable-auto-launch`.
   Keep the default loopback address. Use an empty output directory.
2. Confirm the server reports the RTX 3080 on cuda:0. Run
   `python3 comfy_prompt.py --count 12` inside the same guest with Pillow.
3. Check the server log for model placement and completed jobs.
   Stop the server and verify free GPU memory returns to the original value.

The client queues one 20-step Euler job at a time. Each row gives seed,
filename, elapsed seconds through completion polling, luminance standard
deviation and SHA-256 of decoded RGB pixels. The first job includes model
loading. The client rejects failed jobs, unexpected dimensions, very low
contrast and repeated pixels across seeds. Inspect subject quality separately.

### ComfyUI during a GNOME benchmark and a transcode

With Pillow installed, run
`python3 -B comfy_mixed.py "$EVIDENCE/comfy104/b104" "$EVIDENCE/comfy104/mix105" "$EVIDENCE/comfy104/mix105b"`.
The first argument is the 12-image idle reference. The two mixed runs
contain the exact guest client, launch commands, server logs and PNGs.
Each host/launch file records the guest boot IDs and paths used in that
run. Check them against the current private guests before a new run.
Use a new trial directory for each launch.

The host measures guest clock offsets before and after each run in
desktop, inference and media order. The checker uses the outer limits
of both samples. It includes a seed in the comparison only if its whole
client request fits within the GL benchmark and video progress reports,
and the idle run has the same seed. The server times exclude polling.
The GL benchmark measures a single scene. The separate presentation
probe measures a shared memory surface on the same virtual monitor.

For the peer comparison, pass the workload explicitly. From this
directory, set `root="$EVIDENCE/comfy104"` and run the following.

```sh
for peers in idle video ai both; do
    python3 -B comfy_mixed.py --peers "$peers" "$root/b104" "$root/${peers}106"
done
```

Each trial includes host/samples from split106/sample.py. The sampler
uses the three QEMU process IDs from the live status check. Update the
IDs before a new run. Each row gives host epoch time, graphics and video
clocks in MHz, encoder session count, performance state, used GPU bytes,
host busy ticks, cumulative CPU pressure in microseconds, then desktop,
AI and media process ticks. The test host uses 100 ticks per second.
The replay discards samples outside the common time window. Host busy
cores already include time spent running the guests.

### Remote input during image generation

Run `python3 -B rdp_comfy.py "$EVIDENCE/input109" "$EVIDENCE/comfy104/b104"`
with Pillow. The input109 directory contains the batch launcher and the
exact guest scripts. Each trial uses a fresh Weston server and three
successive FreeRDP connections. The GTK Vulkan application stays open
across the two reconnects. The viewer alternates 15 clicks and 15 Space
presses per connection. The baseline image directory contains the first
12 seeds with idle peers.

Use the monotonic input-to-color measurements for latency. The viewer
also records wall time on both sides of each response. The checker
compares those times with prompt submissions and completion polls.
It counts an input inside a single job only if the entire response
fits within that job after allowing for sampled clock uncertainty.
This window includes polling and does not prove continuous GPU activity.
The pooled p95 uses nearest rank. Individual connections share one app,
so the events are not independent benchmark repetitions.

### Warzone 2100 with ComfyUI on a second guest

Run `python3 -B warzone_comfy.py "$EVIDENCE/game110" "$EVIDENCE/comfy104/b104"`
with Pillow. The first directory contains the batch launcher and the
server, client and AI commands for the private guests. The second
contains the idle reference images from ComfyUI.

The test runs a 1080p Vulkan campaign over three FreeRDP connections.
The viewer clicks to restore focus on each reconnect. Each session
sends Escape four times. The checker verifies the keyboard events,
focus, renderer and sustained menu changes. It measures response
from the client key command to the first of three matching samples.
This includes game animation and screenshot polling.

Compare six play intervals per trial. Each starts one second after a
resume key and ends 3.9 seconds after that key. Use local key times
in each VM. The game trace counts a Wayland commit only after a new
buffer attachment on the game surface. The viewer checks for changes
in the middle 160 rows of a 480 by 270 grayscale screenshot using
CRC32. A changed sample can include a partial update. Polling can
miss changes. Neither count measures physical display refresh.
The batch log prints the number of lines containing PASS in the
viewer log, which the game client does not emit. Use the exit markers
and the replay for acceptance.

### Trace Weston RDP refresh calls

Apply `weston-rdp-paints.patch` with `git apply --unidiff-zero` to
Weston 14.0.2. Build the RDP backend in a private tree. Set
`WESTON_MODULE_MAP=rdp-backend.so=/absolute/path/to/rdp-backend.so`
for the test Weston process. Confirm the module path in weston.log.
Capture stderr in the trial's stdout file as in the game110 launcher.
Keep each test on the isolated link. The probe assumes the 1080p
32-bit shadow surface used here.

```sh
root="$EVIDENCE/trace111"
python3 -B rdp_paints.py "$root/base111/base111" "$root/nsc111/nsc111"
python3 -B rdp_paints.py --pan "$root/short111/short111"
```

Each paint row records monotonic nanoseconds before repaint, after
rendering, before the peer refresh and after the call returns, then
a sampled pixel hash and codec. The probe samples every eighth row
and column in the middle 640 rows. A refresh can submit multiple
rectangles. Call time includes encoding and the FreeRDP handoff.
The client polls a different grayscale region. Do not compare the
hash values across machines or treat counts as packet delivery rates.
The pan test requires six alternating arrow presses per window and
checks motion independently of the two fixed menu brightness probes.

### Live Warzone capture with hardware video coding

Run `python3 -B warzone_stream.py "$EVIDENCE/game112/tcp112" "$EVIDENCE/game112/move112"`
to replay the private GNOME trials. Each directory contains the
desktop and receiver commands. Use fresh guest directories and the
isolated network from stream72. The receiver must listen before the
desktop opens the TCP stream. The control socket accepts only the
fixed sequence numbers from the viewer guest on this private link.

The game uses a 1920 by 1080 virtual monitor at 120 Hz. The sender
feeds NV12 to H.264 NVENC and computes frame checksums over a 1920
by 640 center band before encoding. The receiver uses CUVID low delay,
then scales to 480 by 270 grayscale for the input probes and MD5.
After the game stops, decode the saved live.ts with the same decoder
and filter to a framemd5 file named reference. The checker requires
one matching reference row per received frame, in order.

Use elapsed receiver time for rates. FFmpeg labels the raw input
60 fps even when the capture cadence differs. Align raw checksums
by frame index with the validated stream. The play intervals start
one second after each resume command and end 3.9 seconds after it.
The last stage here is a decoded probe, with no window or display.

For the window113 trials, the receiver also displays the decoded image
in an SDL2 window on a 1920 by 1080 virtual X server. A separate thread
reads the screen, records the same two menu probes and checksums a
480 by 160 grayscale band. Run the checker from this directory with
the path to the local phase-c evidence directory in EVIDENCE.

```sh
python3 -B warzone_stream.py "$EVIDENCE/window113/fixed113b"
python3 -B warzone_stream.py "$EVIDENCE/window113/busy113b" \
  --ai-reference "$EVIDENCE/comfy104/b104"
```

The second command requires Pillow and must fail with "trial failed"
after it checks the AI batch. The video stalled. The checker compares the first
12 generated images to the idle reference and verifies all 38 outputs.
It uses host clock bounds to check that the batch spans the receiver
session. This interval includes stalls.
The screen samples include X readback time. Compression can change a
checksum on a stationary scene. Sample frequency limits the number
of changes we can see. Use the menu transitions for response times.
The sender and receiver scripts in each trial record the exact setup.
They depend on private guest boot IDs and temporary paths.

For trace114, both guests sample the FFmpeg process counters rchar
and wchar from /proc/PID/io every 250 ms. Each trace row gives guest
Unix time, frame counter, bytes read, bytes written and local recording
size in bytes. The desktop counts GStreamer sink renders and the viewer
counts grayscale frames. Process counters include other file operations.
The replay reports intervals of at least a second with both byte counters
unchanged. It rejects sampling gaps longer than a second. Compare the
reported start bounds with allowance for one sampling interval.

```sh
python3 -B warzone_stream.py --ai-reference "$EVIDENCE/comfy104/b104" \
  --single-output "$EVIDENCE/trace114/single114"
```

Use --single-output only when the encoder omits the raw framecrc output.
The checker still compares each decoded probe with the local recording
and checks the number of frames against the sender. It omits the raw
change rate. The dual114 and single114b trials failed. Their traces and
AI checks run before the checker rejects the video results.
Use --single-output --decoder h264 for soft114 and soft114b.
The head114 receiver ran past the AI batch after a stall. Expect
"partial AI overlap" when replaying it with --single-output.

Use --decoder cuda --single-output for native115. The receiver requests
the native H.264 decoder with CUDA acceleration and NV12 transfer.
Keep verbose FFmpeg output in decode.log. The checker inspects context
initialization after stream mapping because the earlier MPEG-TS probe
can initialize a separate software decoder. It checks the frame count,
zero decode errors and the NV12 input to the filters. The longest gap
uses all consecutive decoded frames. It excludes decoder shutdown.

```sh
python3 -B warzone_stream.py --ai-reference "$EVIDENCE/comfy104/b104" \
  --single-output --decoder cuda "$EVIDENCE/native115/cuda115"
```

The relay115 variants read the TCP socket independently and feed FFmpeg
through a pipe. Each socket.trace row records receiver Unix time,
cumulative bytes received and cumulative bytes written to that pipe.
The checker compares the receiver digest with live.sha256. If a separate
software.md5 exists, it also compares the received frame prefix with
that offline decode. A matching prefix never qualifies a partial run.
Expect failures for cuda115b (sender), relay115 (different file digest)
and relay115b (no final decoder byte count after a timeout).

For local116, replay the recording from relay115b on the media VM.
The input is 63,070,052 bytes. Verify its SHA-256 against live.sha256,
detach the temporary network and play the file at its recorded rate.
Keep the same SDL window, grayscale output and screen sampling.
Use the software reference from the original desktop VM for all modes.

```sh
reference="$EVIDENCE/native115/relay115b/software.md5"
python3 -B local_playback.py "$EVIDENCE/local116/idle116" "$reference" idle
python3 -B local_playback.py "$EVIDENCE/local116/soft116" "$reference" software
python3 -B local_playback.py "$EVIDENCE/local116/ai116" "$reference" ai
python3 -B local_playback.py "$EVIDENCE/local116/enc116" "$reference" encode
python3 -B local_playback.py "$EVIDENCE/local116/mix116b" "$reference" ai-encode
# Expected failure at frame 1119
python3 -B local_playback.py "$EVIDENCE/local116/mix116" "$reference" ai-encode
```

The AI checks require Pillow. The checker verifies the decoded probes,
GPU decoder activity and overlap with the specified peers. It reports
the largest interval between decoded probes. The timestamps measure
decoder output, not monitor refresh. The independent encoder reads a
file, encodes 3600 frames with NVENC and discards the output. This
measures contention without a live transport or desktop capture.
Reject a two-second interval without encoder frame progress even if
FFmpeg keeps reporting and the shell writes zero to trial.done. In
mix116 the service timed out. In mix116b a separate 79-second timeout
applied to FFmpeg inside the service.

Every checker now calls `trial_exit.require_trial_exit`. It rejects a
nonzero marker, a service result other than success, and a `run`
script that pipes a command without `set -o pipefail`. Without
pipefail the marker records the status of the last command in the
pipeline, so a failed FFmpeg can still write 0. Trials recorded before
December 16 used `set -euC` without pipefail, so their checkers now
fail with "pipeline without pipefail". Rerun those trials with
`set -euCo pipefail` instead of trusting their markers.
