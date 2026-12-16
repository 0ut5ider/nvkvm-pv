# Phase C blockers: fresh-eyes review

- Date: 2026-12-16
- Role: fresh-eyes reviewer (read-only, no prior involvement, no host access)
- Model: Claude Fable 5.2 (claude-fable-5-2)
- Question: review the open blocking problems in Phase C of nvkvm-pv GPU sharing, challenge the
  current hypotheses, and propose concrete ways to unblock and resolve them.
- Raw excerpts and computed tables: `phase-c-blockers-raw-data.md` in this directory.

Path shorthand: `LOG` = `docs/investigations/guest-stability/2026-12-15-phase-c.md`,
`EV` = `/home/outsider/Projects/kayfabe-pve01/evidence/phase-c`, `src/` is relative to
`/home/outsider/Projects/kayfabe-pve01/upstream/b5-acceptance`.

Confidence labels used below: **verified** (I read the code or data), **inferred** (follows from
verified facts plus public documentation), **guess** (plausible, untested).

---

## 0. Summary

1. **One code-level divergence from bare metal can explain problems 3, 2 and part of 1.** The guest
   maps every `/dev/nvidia0` mapping write-combining (`src/guest/nvkvm_mmap.c:249-252`). The host
   driver at 595.91.07 maps BAR0 registers, which include the usermode doorbell, **uncached**
   (`nv-mmap.c:606-613` at tag 595.91.07, verified). On bare metal the uncached doorbell store
   flushes pending write-combining stores first, so the GPU always sees the new GPPut before the
   kick. In the guest both stores are write-combining and unordered. A doorbell that lands before
   GPPut is a lost kick. The agent's own probe result, `(GPPut, GPGet) = (2, 0)` with an unchanged
   semaphore page at the 10 s timeout (LOG:1845-1848, LOG:1879-1881), is exactly what a lost kick
   looks like. This is a hypothesis (inferred), with a cheap decisive test. See 1.2.
2. **The event relay has three real lost-wakeup defects** (verified in code), any of which leaves a
   thread in `poll()` forever, which matches the mix116 encoder stall
   (`EV/local116/mix116/encoder/stall.log`). See 2.2.
3. **The live "receiver stall" evidence is contaminated by transport.** The three trace114 freezes
   lasted 27.08 s, 54.32 s and 54.89 s. Those are (2^7-1) and (2^8-1) times 0.213 s, the Linux TCP
   retransmission backoff grid. The test link is a hot-plugged QEMU `-netdev stream` unix socket
   (`EV/stream72/network.py:38-39`), not what Proxmox will deploy. The "software decode never
   stalled" control is n=2. See 3.
4. **The host control for NVENC startup is underpowered.** 200 clean host starts
   (`2026-12-14.md:40`) cannot exclude a 1 to 1.5 percent failure rate (13 percent and 5 percent
   chance of 200 clean starts respectively). The same applies to every "passed 200" control in the
   record. See 1.1.
5. Problems 5 and 6 are measurement and policy questions more than defects. Problem 4 is likely the
   same test-rig link. See 4 to 6.

Ranking by how much each blocks everyday use: problem 2 and 1 (a frozen stream), problem 3 (a
12-second failed start, has a workaround), problem 6, problem 7, problem 5, problem 4.

---

## 1. Problem 3: NVENC startup errors 10 and 20 (blocking; analysed first because it has the best data)

### 1.1 What the evidence shows and does not show

Shows (verified against the log):

- Errors 10 and 20 are the same event: a 10.000 s user-space timeout after `RM_MAP_MEMORY_DMA`
  at the second of two identical call sites (LOG:1749-1756, LOG:1801-1803).
- At the timeout the channel's USERD shows GPPut=2, GPGet=0 and the 4096-byte system page is
  unchanged. On every success both show completion within about 1 ms (LOG:1843-1848, LOG:1876-1881).
- All forwarded ioctls return success. The waiting thread spins in user space on `gettimeofday`
  (LOG:449-455). No nvkvm call is in flight during the wait (LOG:698-711).
- Not explained by guest VRAM budget (LOG:1713-1722), vCPU placement (LOG:575-590), CUDA context
  mode (LOG:630-641), module reload or guest reboot (LOG:528-552).

Does not show:

- **Whether the GPU ever received the submission.** The agent says this itself (LOG:1850-1854). No
  host-side observation of the same USERD exists.
- **Whether bare metal does the same.** The only host control is "200 starts with guest CUDA
  active" (`2026-12-14.md:40-41`). Observed guest rates are about 1 to 3 percent (5/320 at
  LOG:575-581, 1/320 at LOG:601-604, 15/960 at LOG:630-634, 5/285 at LOG:697-700, 5/167 at
  LOG:729-731). At 1 percent, 200 clean starts happen 13 percent of the time. CLAUDE.md section 2
  makes this the first rule of the project, and the control was not rerun at a size that can
  decide. The controls "stock 3997287 passed 200" and "374d47c passed 200"
  (`2026-12-14.md:43-45`) have the same weakness, so the implied "regression in 90573a7" reading is
  unsupported. The later idle-peer failures (PHASE-C-ISSUES.md, issue 6, 2026-12-14 paragraph)
  already contradict "needs a concurrent peer".

Flawed or weak reasoning:

- "This weighs against sustained guest budget exhaustion" (LOG:1724) is right, but four later
  experiments (rm88, rm89, queue90, queue91) kept refining the guest-side view of the same moment.
  After queue91 the guest side was exhausted. Every further guest-only probe is wasted
  measurement until there is a host-side or intervention experiment.
- The NVML host session sampling (LOG:657-690, LOG:1894-1913) cannot observe queue progress, as the
  log admits. It should not be repeated.

### 1.2 Leading hypothesis: lost doorbell from memory-type mismatch (inferred, untested)

Facts (verified):

- Guest: `if (ctx->dev_id == NVKVM_DEV_CTL || ctx->dev_id == NVKVM_DEV_UVM) ... else
  vma->vm_page_prot = pgprot_writecombine(...)` at `src/guest/nvkvm_mmap.c:249-252`. Every
  `/dev/nvidia0` mapping, including BAR0 registers, is write-combining (WC) in the guest.
- Host driver 595.91.07, `kernel-open/nvidia/nv-mmap.c:606-613`: `IS_REG_OFFSET` mappings get
  `NV_MEMORY_UNCACHED`. Lines 615-623: `IS_UD_OFFSET` framebuffer mappings also get
  `NV_MEMORY_UNCACHED`. Other BAR1 mappings follow the per-mapping `mmap_context->caching`
  (lines 626-637). System memory follows `at->cache_type` (line 745).
- So nvkvm's two-way rule (ctl and uvm are write-back, everything else is WC) differs from the
  host's per-mapping rule in at least the register case.
- The code comment that justifies the rule says a WB doorbell "would leave the ring store in cache"
  (`nvkvm_mmap.c:244-247`). That is true, but WC also buffers. The correct type for a doorbell is
  uncached (UC), which is what the host uses.

Mechanism (inferred from the Intel SDM, volume 3, section on write combining): WC stores sit in
WC buffers until an eviction event, and the order in which different WC buffers reach the bus is
not specified. A store to UC memory is one of the events that flushes WC buffers first. On bare
metal the user-mode driver writes GPPut (USERD, WC or UC) and then the doorbell (UC), so GPPut is
always visible before the kick. In the guest both are WC. If the doorbell buffer is evicted first,
the GPU looks at the channel, finds GPPut unchanged, and does nothing. GPPut then lands with no
kick behind it. Nothing else rings that channel, so the first submission of a new channel waits
until the driver's 10 s timeout.

Why this fits: (2, 0) and an unchanged semaphore page; about 1 percent rate; all ioctls succeed;
a fresh process works; sensitivity to tracing and peer load (more interrupts and exits around the
two stores change eviction timing); compute workloads never notice, because the next submission's
doorbell picks up the stranded entries.

What I am unsure about (guess level): how often real CPUs evict out of order, whether USERD is UC
or WC on this GPU on bare metal, and whether KVM on pve01 honours the guest's PAT type for these
pages. `ARCHITECTURE.md:343-349` says Intel EPT ignored guest PAT for the window pages in the WB
case, which hints that pve01 behaviour depends on CPU vendor and kernel. That needs one read-only
check (experiment A1).

### 1.3 Other explanations not yet ruled out

| # | Alternative | Status |
|---|---|---|
| a | Guest USERD mapping is not the page the GPU reads (aliasing in the sparse window, the class of bug in CLAUDE.md section 4, "28/28 is not proof") | Open. Guest would read its own GPPut=2 and a stale GPGet=0. Host view decides (A3). |
| b | Work-submit token or another output field corrupted in forwarding, so the kick targets another channel | Open. The agent compared return and status tuples (LOG:420-425), never output payloads. |
| c | Host driver or GPU fault that bare metal also has (first use of the NVENC engine under contention) | Open because the host control is underpowered (A2). |
| d | Guest reads are stale (EPT or PTE points at the anonymous backing after a MAP_FIXED swap) | Less likely, the same mappings work 99 percent of the time, but A3 covers it. |

### 1.4 Next experiments, in dependency order

- **A1 (read-only, minutes).** On the host read `/sys/kernel/debug/x86/pat_memtype_list` for the
  GPU BAR0 and BAR1 ranges while a guest NVENC process is up, and the same file in the guest for
  the window GPAs. Confirm: host shows `uncached-minus` for BAR0 and the guest shows
  `write-combining` for the matching GPA. Kill: the guest type already equals the host type.
- **A2 (host control at a deciding size).** Run the same one-frame H.264 command natively on pve01,
  1500 starts, half with guests idle and half with a CUDA peer. Rule of three: 0/1500 bounds the
  host rate below 0.2 percent. Confirm nvkvm fault: 0 host failures. Kill: any host start that
  times out at 10 s. Use the same FFmpeg build as the guest (the earlier control used 7.1.5
  against 7.1.6, `2026-12-14.md:41-42`).
- **A3 (intervention, decides between lost kick, aliasing and host fault).** Extend the existing
  LD_PRELOAD observer (`EV/queue91d/status.c`) with a watcher thread. When a channel shows
  GPPut != GPGet for 50 ms after the DMA map, the watcher (1) rewrites the same work-submit token
  to the same doorbell address, followed by `sfence`, and (2) records whether GPGet then advances.
  Capture the token from the `0xc36f0108` control output and the doorbell address from the mmap
  hook. Outcomes:
  - Re-kick completes the submission and the process then succeeds: lost or misordered kick.
    The WC theory or alternative b stands. Compare the token the guest saw with the token the stub
    logged to split those two.
  - Re-kick does nothing: add a stub debug command that reads GPPut and GPGet through the stub's
    own mirror of the USERD mapping. Host GPPut=0 means aliasing (alternative a). Host GPPut=2 and
    GPGet=0 means the channel is not runnable on the host (alternative c).
- **A4 (candidate fix as an A/B).** Guest module parameter that maps `/dev/nvidia0` mappings of
  64 KiB or less with `pgprot_noncached` and leaves larger ones WC. Run ABBA blocks, at least 1000
  starts per arm on one boot. Confirm: 0/1000 in the UC arm against the usual 10 or more per 1000.
  Kill: 3 or more failures in the UC arm.

### 1.5 Fixes and workarounds

- **Fix (if A3 or A4 confirms): make guest memory type follow the host per mapping.** QEMU already
  sees each `RM_MAP_MEMORY` and can classify register, USERD and framebuffer mappings, or the stub
  can report the type. Return it in the `MMAP_ON_ISOLATE` response and let the guest choose UC, WC
  or WB. Risk: a wrong UC on a large upload mapping costs throughput (the project has measured
  130x and 8.9x penalties from wrong types, `ARCHITECTURE.md:321-349`), so the full parity suite
  must rerun. Touches guest mmap, wire protocol, QEMU handler: three files, one protocol field,
  needs both sides deployed together.
- **Workaround in place: one retry with a fresh process** (LOG:1936-1962). Keep it. It costs about
  12 s on the affected start and cannot help a live stream that is already running.
- Do not widen any allowlist for this. Nothing was denied.

### 1.6 Stop doing

- More guest-side passive probes of the same moment (rm88 to queue91 lineage).
- NVML session and FPS sampling as a diagnostic for init (LOG:1907-1911 already shows it cannot
  classify).
- Variations of FFmpeg options (context mode, CPU pinning, input type). Five such sweeps changed
  nothing.
- Any 200-start control. Size controls from the observed rate.

---

## 2. Problem 2: NVENC stalls mid-stream (blocking)

### 2.1 Evidence

One event. `EV/local116/mix116/encoder/stall.log` shows thread `enc0:0:h264_nve` in `do_sys_poll`
at frame 1119 for 79 s, with `cuda-EvtHandlr` and two others also in poll (LOG:2742-2747,
verified in the file). Encoder utilization read zero in one sample. No network was involved.

What is missing: which fd and timeout the poll used, whether the guest fd was armed, whether the
host stub was polling that fd, the encoder channel's GPPut and GPGet, and whether any forwarded
request was in flight. One `ps` snapshot cannot separate "completion event never delivered" from
"frame never kicked".

The live-run sender stalls (LOG:2617-2622, LOG:2662-2666) cannot be counted as encoder stalls.
The sender uses the tee muxer with `onfail=abort` into a TCP socket, so a transport stall blocks
the encoder by backpressure. See section 3.

### 2.2 Verified defects in the event relay (each is a lost wakeup)

1. **Dropped event with a stuck arm flag.** When the guest has no free VQ_EVT buffer, QEMU drops
   the poll event (`src/qemu/virtio_nvgpu.c:819-825`). The comment says this is recoverable
   because "the guest re-arms its poll and the still-readable host fd re-fires". Both halves are
   wrong:
   - The guest sets `poll_armed` to 1 before arming and only `nvkvm_evt_deliver()` clears it
     (`src/guest/nvkvm_main.c:3376-3395`, `:694-707`). After a drop it stays 1, so the guest never
     arms again.
   - The stub disarms after one shot (`src/stub/nvkvm_stub.c:3884`), and the host driver clears
     its pending flag when polled (`nv.c:2330-2333` at tag 595.91.07). The fd is no longer
     readable.
   The fd is then dead for wakeups for the rest of its life. A waiter with a timeout degrades to
   polling. A waiter without one hangs. The pool is 16 buffers for the whole VM
   (`src/guest/nvkvm_virtio.c:442`) and is shared with UI_INFO and per-frame RELEASE events on a
   desktop guest. The drop is logged only under `NVKVM_DEBUG`, so it is invisible in every run so
   far. How often it happens is unknown (guess: rare, more likely when a vCPU is descheduled on the
   loaded 8-CPU host).
2. **Silent arm failure.** `poll_arm()` returns without arming when the handle has no fd or the
   256-entry set is full, and the caller sends OK regardless (`src/stub/nvkvm_stub.c:767-780`,
   `:3264-3268`). The guest then holds `poll_armed = 1` for an fd nobody watches.
3. **Event mask narrowing.** The stub polls for `POLLIN` only (`nvkvm_stub.c:3860`) and forwards
   only those revents. The host driver reports `POLLPRI | POLLIN` (`nv.c:2332`). A guest caller
   that polls for `POLLPRI` alone would have the event consumed by `atomic_xchg` in `nvkvm_poll`
   and filtered out by the kernel. Whether any NVIDIA library does that is a guess; `strace -e
   poll,ppoll` on the encoder thread answers it in a minute.

Lesser points (notes): the arm is a synchronous round trip on QEMU's TX thread with the BQL held
(`src/stub/nvkvm_stub.c:3141-3151` describes this path), once per wait, and `cuda-EvtHandlr` polls
about 140 times per second (LOG:703-704). When the SPSC ring is enabled the stub reader thread
does not poll os-event fds at all while it spins in the ring loop (`nvkvm_stub.c:3125-3190`); the
ring is off by default, so this is a note.

### 2.3 Shared cause with problem 3

If the WC theory in 1.2 holds, a lost kick on the encoder channel in steady state produces exactly
this picture: the frame is never encoded, the completion event never fires, the thread waits in
poll, utilization is zero, and nothing submits again because the pipeline waits for that frame.

### 2.4 Next experiments

- **B1 (instrument first, cheap).** Make the three silent paths loud and countable without debug
  mode: a QEMU counter and warning for dropped VQ_EVT pushes, a stub error reply when an arm does
  not take, and a guest debugfs file listing per-fd `poll_armed`, `poll_events`, and every
  in-flight virtio request with its age and command. Rerun mix116 until one stall. Confirm relay
  loss: drop counter above zero or an fd with `poll_armed = 1` that is absent from the stub set.
  Kill: all counters zero and the fd armed on both sides during a stall.
- **B2 (stall forensics kit, replaces the single `ps`).** On a flat frame counter for 3 s, the
  harness captures before any kill: per-thread `wchan`, `/proc/PID/task/TID/syscall` (poll fds
  and timeout), the B1 debugfs file, the encoder channel's GPPut and GPGet through the observer,
  and guest `dmesg`. This one capture splits lost event from lost kick from stuck ioctl.
- **B3.** If A4's UC mapping exists, run mix116 conditions in both arms. The stall rate is low
  (1 in 2 so far), so size the run in frames: target 30 runs of 3600 frames per arm.

### 2.5 Fixes

- Relay: make the arm level-triggered on the guest side. On a drop QEMU must retry the push when a
  buffer returns, or the guest must clear `poll_armed` on poll timeout and re-arm. The stub must
  return an error when it did not arm. Poll for `POLLIN | POLLPRI`. Grow or split the 16-buffer
  pool so display events cannot starve wakeups. Risk: low, two files per side, unit-testable with
  an injected drop.
- Kick: the memory-type fix in 1.5.
- Workaround: an inner per-frame encoder timeout that restarts the encoder. It hides the fault and
  drops frames. Acceptable only for the test harness.

---

## 3. Problem 1: live H.264 hardware decode stalls on the receiver (blocking, but the evidence needs repair first)

### 3.1 What I found in the raw traces (verified)

- **Freeze durations sit on the TCP backoff grid.** Receiver byte counters in
  `EV/trace114/{single114b,head114,dual114}/receiver.trace` are frozen for 27.08 s, 54.32 s and
  54.89 s (250 ms sampling). With an initial retransmission timeout R, TCP recovers at
  (2^k - 1) R. 27.08/127 = 0.2132, 54.32/255 = 0.2130, 54.89/255 = 0.2153. Linux's minimum RTO on
  a LAN is 200 ms plus a small variance term, so R = 0.213 is what you expect. Three of three
  freezes on that grid is very unlikely by chance (inferred). An application-level stall ends when
  the application resumes, at an arbitrary time.
- **The link was alive in the other direction.** In head114, all 24 UDP key events from the
  receiver reached the desktop on schedule during the freeze (`EV/trace114/head114/input.log`
  lines 11-25, freeze from 1797430729.9 to 1797430784.3). So neither QEMU main loop was blocked
  for the whole freeze. The loss is specific to the desktop-to-receiver TCP flow or its ACKs.
- **head114 resumed 19 s after the sender process was killed** (sender trace ends at 1797430765.5,
  receiver resumes at 1797430784.3 and reads 6.3 MB in 0.5 s). The sender kernel was still
  retransmitting. The receiver was not blocked in the decoder at that point; it was waiting for
  bytes.
- **The link is a lab artifact.** `EV/stream72/network.py:38-39` creates it with
  `netdev_add type=stream` over a unix socket plus a hot-plugged `virtio-net-pci`. All packets go
  through both QEMU main loops. PHASE-C-ISSUES.md issue 3 records that this QEMU binary carries
  uncommitted `hw/virtio/` patches.
- **Two runs stopped at the identical sender position.** head114 and single114b both stop at
  sender frame 1717, rchar 5340891046, wchar 41418877 (raw data file, section 7), while the
  receivers froze at different frames (1419 and 1684). The log mentions the equal frame count
  (LOG:2664-2665) and draws no conclusion. Backpressure cannot produce the same sender position
  from different receiver positions. This is unexplained and cheap to chase (C3).

### 3.2 Problems with the current reasoning

- "Software decode never stalled" rests on two runs (LOG:2657-2658). With 6 failures in 8
  hardware runs, two clean software runs occur by chance about 13 percent of the time (Fisher
  exact, my computation). The log says "two passes cannot establish reliability" (LOG:2671) and
  then the summary treats software decode as the clean control.
- "Local file playback passed 6/6" (LOG:2729-2740) removes the network and the live sender at
  once. It is equally consistent with "the stall is transport" and "the stall needs live timing".
- relay115b is the only run that shows a receiver-side stall with delivery complete
  (LOG:2706-2715; `EV/native115/relay115b/socket.trace` ends with received 63070052, written
  56077956). It has no thread-state capture, so "the hardware decoder stopped" is not shown. FFmpeg
  may have been blocked in the decoder, in the SDL output on the software X server, or on the
  stdout pipe to the Python reader. n=1.
- The guest agent timeouts during stalls (LOG:2610-2612, LOG:2376-2377) were never followed up.
  The agent goes through the QEMU main loop. A blocked main loop is a different fault class from
  a blocked decoder, and nvkvm has a known path that holds the BQL for up to 30 s
  (`src/qemu/nvkvm_isolate.c:520-542`: synchronous open, close, mmap, munmap, poll-arm and PRIME
  commands wait on the single stub reader thread with the BQL held).

### 3.3 Alternative explanations to separate

| # | Explanation | What supports it |
|---|---|---|
| T | Packets or ACKs on the lab link are dropped or stuck for seconds; TCP backoff sets the visible duration | Backoff grid, UDP corruption in problem 4, link type |
| Q | Short QEMU main-loop stalls (BQL held by nvkvm control commands, possibly waiting on the host RM lock that all VMs share) start the loss; hardware decode adds such commands on the receiver, software decode adds none | Guest agent timeouts, hw versus sw difference, BQL comment |
| K | Lost kick or lost event in the decoder (same roots as problems 2 and 3) | relay115b, hw-only pattern |
| H | Harness: Python reader, SDL window, screen grabbing | Not excluded for relay115b |

More than one can be true. T alone explains the trace114 durations. K or H is needed for relay115b.

### 3.4 Next experiments

- **C1 (transport truth, no code change).** Rerun the trace114 matrix with, in both guests:
  `ss -tin` on the stream socket every 250 ms, `tcpdump` on the private NIC, `nstat` before and
  after, and a 10 Hz ICMP ping in both directions. On the host: a QMP `query-status` round trip
  every 100 ms against each QEMU, with timestamps. Confirm T: `backoff` of 7 or 8 and
  retransmissions that leave the desktop NIC and do not reach the receiver NIC. Confirm Q: QMP
  round-trip gaps at freeze onset. Kill T and Q: receiver advertises a zero window while pings and
  QMP stay prompt, which means the application stopped reading.
- **C2 (remove the lab link).** Repeat the live test over the transport Proxmox will really use: a
  bridge with tap and vhost-net. 8 hardware-decode runs. If the freezes vanish, problem 1 as
  reported is mostly a rig artifact, and so is problem 4.
- **C3 (determinism check).** Repeat the head114 configuration three times. If the sender stops at
  frame 1717 again, bisect on frame count, byte count and scene time. Kill: three different stop
  positions.
- **C4 (power the control).** 8 software-decode runs under the same load, same link. Fewer than 2
  failures in 8 keeps the hardware-only reading alive.
- **C5.** Use the B2 forensics kit on the receiver so the next relay115b-type event shows which
  thread waits where.

### 3.5 Fixes and workarounds

- If T: use vhost-net or a bridge for inter-VM streaming and stop using the stream netdev.
- If Q: move the synchronous control round trips off the BQL (the code comment at
  `nvkvm_isolate.c:526-527` already names this as the proper fix) and move blocking `close()` of
  NVIDIA fds off the stub reader thread. Risk: threading-model change in QEMU, high blast radius,
  needs the full B.5 soak again.
- If K: fixes from 1.5 and 2.5.
- Everyday workaround today: software decode on the receiver (weakly supported, n=2) or RDP,
  which passed its reconnect and input tests (LOG:2064 onward, LOG:2460-2488).

### 3.6 Stop doing

- Measuring response times and frame matches on runs that use the stream netdev until C1 or C2 is
  done.
- Swapping decoder implementations (CUVID versus native). Both stalled; the variable is elsewhere.
- Letting harness timeouts (52 s sender limit, 76 s watchdog) end a stall without a state capture.

---

## 4. Problem 6: uneven GPU time sharing (blocking for the desktop use case, but mostly a policy gap)

Assessment:

- 53 fps idle against 32 fps with one saturating AI peer (LOG:2391-2396) is about 60 percent. Two
  clients that both want the whole GPU get about half each under the driver's default round-robin
  timeslicing. The host activity readings of 50/50, 25/75 and 43/57
  (`2026-12-15-proxmox.md`, "Process activity on the shared card") say the same. I read this as
  the scheduler working as designed with equal weights, not as a fault. "Uneven" is the wrong
  word; "no priority for the interactive VM" is the gap. (inferred)
- The third VM added nothing (32 with AI, 32 with both), so the drop is not a simple 1/N share.
  One ordered trial per condition (LOG:2405-2407) cannot say more.
- The Warzone submission rate did not drop under the same load (LOG:2504-2514), so the effect is
  workload dependent. glmark2 at an uncapped rate measures throughput, not perceived smoothness.

Experiments:

- **D1.** Define the requirement first (decision for Adrian): for example "the desktop VM keeps
  its capped frame rate while peers saturate". Then measure a vsync-capped 60 Hz scene, frame-time
  p99, with and without the AI peer. If p99 holds, the issue is closed as stated.
- **D2.** Policy lever test. QEMU already intercepts the scheduling controls and answers four of
  them with a fake success (`src/qemu/nvkvm_ctrl_allowlist.h:425-505`), and forwards
  `0xa06c0103` (line 260, I believe this is the TSG timeslice control; verify against
  `ctrla06c.h`). Have QEMU set a per-VM timeslice on every channel group a VM creates (short for
  AI, long for desktop), then repeat the split106 table. Confirm: desktop fps moves with the
  ratio. Kill: no change, in which case the limit is not runlist time.
- Note (security, not this problem): if `0xa06c0103` is the timeslice control, a guest can today
  lengthen its own timeslice. QEMU should clamp it.

Risk of the fix: medium. It touches the allowlist gate, which CLAUDE.md section 8 says must not
be widened speculatively. Setting a value from QEMU on the guest's behalf is not a widening, but
the interleave and realtime controls need `CAP_SYS_NICE` on the host and should stay denied.

## 5. Problem 7: Proxmox integration is a staged prototype (blocking for everyday use, no technical unknown found)

I did not audit the 1115-line Proxmox log in depth. From its final sections: commands were tested
in a private mount namespace, not under systemd boot ordering or a cold driver load, and the host
has no modeset node (`2026-12-15-proxmox.md`, last section). The remaining work is integration
testing, not investigation. Two items from this review belong in its acceptance list: the inter-VM
network type (section 3) and committing the QEMU patch set so the binary is reproducible
(PHASE-C-ISSUES.md issue 3). The second one also blocks every fix proposed here, because fixes in
`src/qemu` need a trustworthy rebuild.

## 6. Problems 5 and 4 (notes)

- **Problem 5, latency 287 to 317 ms.** The same menu action measures 201 to 226 ms over the
  hardware stream with idle peers (LOG:2579-2582) and 266 ms over RDP (LOG:2504). A simple colour
  change over RDP measures 35.6 ms (LOG:2472-2476). So most of the 290 ms is the Warzone menu
  animation plus 32 Hz screen sampling (LOG:2625-2628), not the path. Stop using the menu as the
  probe. Run the input109 colour-flip application over the NVENC stream path. Only if that is far
  above 35 ms is there a latency problem to investigate.
- **Problem 4, UDP corruption.** Same lab link, 12 Mbit/s H.264 in MPEG-TS over UDP with no
  recovery, receiver stopped early by design (LOG:2568-2573). Likely socket or queue overflow
  (guess). Recheck after C2 on the real transport. Do not spend more on it now.

---

## 7. Shared root cause across problems 1 to 3

My ranking of shared causes, with honest confidence:

1. **Lost kick from the WC doorbell mapping** (1.2). Explains 3 directly, 2 if a steady-state kick
   is lost, and the relay115b part of 1. Confidence: moderate. The code divergence is verified; the
   causal link is not tested. A3 and A4 decide it.
2. **Lost wakeup in the poll relay** (2.2). Explains 2 and the relay115b part of 1. Does not
   explain 3, where the waiter spins in user space and never polls. Confidence that the defects
   are real: high. Confidence that they caused the observed stall: low to moderate.
3. **BQL-held control round trips coupled to the host RM lock.** Could link peer load to stalls in
   another VM and explains the guest agent timeouts. Confidence: low, no direct evidence. C1's QMP
   probe tests it at no cost.

The agent's working assumption that problems 1 and 2 "may have different causes" (LOG:2752-2753)
is fair. My addition is that problem 1's main data set measures a transport effect, so it should
not be used to reason about the decoder at all until C1 or C2 is done.

## 8. Recommended order of work

1. A1 (memory-type check) and B1 (make silent paths loud). Read-only or tiny changes, each
   verifiable in minutes.
2. A2 (host control, 1500 starts). No code. Decides whose bug problem 3 is.
3. C1 and C2 (transport truth). No code. May remove most of problem 1 and all of problem 4.
4. A3, then A4 (re-kick, then UC mapping A/B). One observer change, one guest module parameter.
5. B2 and B3 on the mid-stream stall with the instruments from steps 1 and 4.
6. Relay fixes (2.5) regardless of outcome. They are real defects with low blast radius.
7. D1 and D2 after Adrian sets the sharing requirement.

## 9. Limits of this review

- I had no host or guest access. Nothing here was run against the GPU.
- I read the December 16 sections of the Phase C log closely (LOG:405-760, LOG:1657-2000,
  LOG:2279-2760) and skimmed the rest by heading. I sampled raw evidence for trace114, native115
  and local116 only.
- The WC ordering argument rests on Intel SDM behaviour that I cited from memory, and on the
  595.91.07 open kernel module source, which I fetched and read. The proprietary user-mode driver's
  exact store sequence is not visible to me.
- The TCP backoff reading is an inference from three durations. C1 can kill it in one run.
