## Fresh-eyes review: Phase C blocking issues in nvkvm-pv GPU sharing

You are a senior reviewer with no prior involvement. Your job: review the open blocking problems in Phase C and propose concrete ways to unblock and resolve them. Challenge the current hypotheses; do not just restate them.

### System in one paragraph
nvkvm-pv shares one RTX 3080 (10 GiB, NVIDIA driver 595.91.07) between Linux VMs on a Proxmox host. A guest kernel module forwards NVIDIA RM ioctls over virtio to a patched QEMU device, which replays them through one sandboxed host "isolate" process per guest process. Per-VM VRAM budgets are enforced (test VMs: desktop 4 GiB, AI 3 GiB, media 2 GiB). Phase B.5 (stability) passed, including a 12-hour run. Compute is near passthrough (99.7% matmul).

### Open problems (as reported by the implementing agent; verify against the docs)
1. Live H.264 hardware decode stalls on the receiver VM while the desktop VM streams NVENC video over TCP and the AI VM runs ComfyUI. Both CUVID and FFmpeg native h264+CUDA stall (freezes of 27 to 55 s). Software decode never stalled. In one run all bytes arrived intact (SHA-256 matched) but the hardware decoder stopped at frame 2256 of 2564. Local file playback of that exact recording with hardware decode passed 6/6, including under AI + encode load.
2. NVENC encoder stalls mid-stream (stuck at frame 1119 for 79 s, encoder thread waiting in poll, utilization 0) under combined decode + encode + AI load, with no network involved.
3. Intermittent NVENC startup failures: InitializeEncoder "generic error (20)" and error 10. A fresh process usually recovers (191/192 first try, 192/192 with one retry). Tracked as Phase C issue 6.
4. UDP streaming produced corrupt packets (105 and 45 mismatched frames); TCP was clean.
5. Input-to-visible latency ~287 to 317 ms median over the stream (includes menu animation).
6. GPU time is shared unevenly: desktop graphics fell from 56 to 31 FPS under concurrent AI + transcode while VRAM isolation held.
7. Proxmox integration is still a staged prototype.

### Where to read (absolute paths)
- Phase C investigation log (2760 lines, newest sections at the end; the December 16 sections from line ~1657 cover NVENC errors, queue positions, receiver stalls): /home/outsider/Projects/kayfabe-pve01/upstream/b5-acceptance/docs/investigations/guest-stability/2026-12-15-phase-c.md
- B.5 log and NVENC idle-failure analysis: /home/outsider/Projects/kayfabe-pve01/upstream/b5-acceptance/docs/investigations/guest-stability/2026-12-14.md
- Phase C issue list: /home/outsider/Projects/kayfabe-pve01/nvkvm-pv/docs/investigations/guest-stability/PHASE-C-ISSUES.md
- Architecture and project rules: /home/outsider/Projects/kayfabe-pve01/upstream/b5-acceptance/ARCHITECTURE.md and CLAUDE.md in the same directory
- Source: /home/outsider/Projects/kayfabe-pve01/upstream/b5-acceptance/src/ (qemu = host device and isolates, guest = guest kernel module, broker, abi, common)
- Desktop integration tests and checkers: /home/outsider/Projects/kayfabe-pve01/upstream/b5-acceptance/tests/integration/desktop/
- Raw evidence (logs, traces per experiment; e.g. game112, live*, local116, relay115b): /home/outsider/Projects/kayfabe-pve01/evidence/phase-c/ and /home/outsider/Projects/kayfabe-pve01/evidence/pve01/
- Git history: branch feature/phase-c-desktop in the b5-acceptance worktree (git log is useful).

### What to produce
For each blocking problem, ranked by how much it blocks everyday use:
- Your assessment of the current evidence: what it does and does not show, gaps or flawed reasoning, alternative explanations the agent has not ruled out (e.g. ioctl forwarding paths that block, event/notification delivery such as RM events or semaphores/fences across the virtio boundary, isolate scheduling, host CPU contention, guest polling, timeouts in the QEMU device).
- Concrete next experiments, each with the observation that would confirm or kill the hypothesis.
- Candidate fixes or workarounds, with risk.
- Anything you would stop doing (dead ends, wasted measurement).
Also flag any shared root cause you suspect across problems 1 to 3. Mark each item blocking or note. Cite file:line or evidence paths for every claim. Say plainly when you are guessing.

### Rules
- Read-only review. Do not edit, create, or delete any file except your report directory. Do not change Git state.
- Do NOT ssh to pve01 or any remote host. Guests are running there and a bad command can freeze the GPU host. Everything you need is local.
- Use only your file, search, and shell tools on the assigned task. Do not call memory, journal, T3, or other MCP tools. Do not start subagents, threads, other agent CLIs, or any delegate skill.
- Before returning, write your full final report and the raw data you gathered (notable excerpts with paths and line numbers) to /home/outsider/Projects/kayfabe-pve01/upstream/b5-acceptance/docs/agents/2026-12-16-review-fable/. Name the report phase-c-blockers-review-fable.md. Start it with the date (2026-12-16), your role (fresh-eyes reviewer), the question, and your model name.
- Reply with a short status (completed or blocked) and the report path.
