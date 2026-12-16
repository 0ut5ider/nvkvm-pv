# Raw data gathered for phase-c-blockers-review-fable.md (2026-12-16)

## 1. NVIDIA open-gpu-kernel-modules tag 595.91.07, kernel-open/nvidia/nv-mmap.c lines 596-640
Source: https://raw.githubusercontent.com/NVIDIA/open-gpu-kernel-modules/595.91.07/kernel-open/nvidia/nv-mmap.c (fetched 2026-12-16)
```c
        NvU64 access_start = mmap_context->access_start;
        NvU64 access_len = mmap_context->access_size;

        // Ensure size is correct.
        if (NV_VMA_SIZE(vma) != memareaSize(mmap_context->memArea))
        {
            ret = -ENXIO;
            goto done;
        }

        if (IS_REG_OFFSET(nv, access_start, access_len))
        {
            if (nv_encode_caching(&vma->vm_page_prot, NV_MEMORY_UNCACHED,
                        NV_MEMORY_TYPE_REGISTERS))
            {
                ret = -ENXIO;
                goto done;
            }
        }
        else if (IS_FB_OFFSET(nv, access_start, access_len))
        {
            if (IS_UD_OFFSET(nv, access_start, access_len))
            {
                if (nv_encode_caching(&vma->vm_page_prot, NV_MEMORY_UNCACHED,
                            NV_MEMORY_TYPE_FRAMEBUFFER))
                {
                    ret = -ENXIO;
                    goto done;
                }
            }
            else
            {
                if (nv_encode_caching(&vma->vm_page_prot,
                        rm_disable_iomap_wc() ? NV_MEMORY_UNCACHED : mmap_context->caching, 
                        NV_MEMORY_TYPE_FRAMEBUFFER))
                {
                    if (nv_encode_caching(&vma->vm_page_prot,
                            NV_MEMORY_UNCACHED_WEAK, NV_MEMORY_TYPE_FRAMEBUFFER))
                    {
                        ret = -ENXIO;
                        goto done;
                    }
                }
            }
        }
```
## 2. Same tag, kernel-open/nvidia/nv.c nvidia_poll lines 2290-2340
```c
nvidia_poll(
    struct file *file,
    poll_table  *wait
)
{
    unsigned int mask = 0;
    nv_linux_file_private_t *nvlfp = NV_GET_LINUX_FILE_PRIVATE(file);
    unsigned long eflags;
    nv_linux_state_t *nvl;
    nv_state_t *nv;
    NV_STATUS status;

    if (!nv_is_control_device(NV_FILE_INODE(file)))
    {
        if (!nv_is_open_complete(nvlfp))
        {
            return POLLERR;
        }
    }

    nvl = nvlfp->nvptr;
    if (nvl == NULL)
    {
        return POLLERR;
    }

    nv = NV_STATE_PTR(nvl);

    status = nv_check_gpu_state(nv);
    if (status == NV_ERR_GPU_IS_LOST)
    {
        NV_DEV_PRINTF(NV_DBG_INFO, nv, "GPU is lost, skipping nvidia_poll\n");
        return POLLHUP;
    }

    if ((file->f_flags & O_NONBLOCK) == 0)
        poll_wait(file, &nvlfp->waitqueue, wait);

    NV_SPIN_LOCK_IRQSAVE(&nvlfp->fp_lock, eflags);

    if ((nvlfp->event_data_head != NULL) || nvlfp->dataless_event_pending)
    {
        mask = (POLLPRI | POLLIN);
        nvlfp->dataless_event_pending = NV_FALSE;
    }

    NV_SPIN_UNLOCK_IRQRESTORE(&nvlfp->fp_lock, eflags);

    return mask;
}

```
## 3. Guest cacheability rule, src/guest/nvkvm_mmap.c:236-252
```c
	/*
	 * Cacheability by device class.  nvidiactl/nvidia-uvm mmaps are pinned
	 * SYSTEM memory (the host backs them as WB RAM memslots; smaps shows no
	 * VM_IO) — they must be WB-cached, or the CPU reads them uncached.  The
	 * channel completion semaphore lives here; mapping it write-combining
	 * made cuCtxSynchronize's poll an uncached read (~3us vs ~0.36us host,
	 * 8.9x), serializing decode and starving the GPU (0-5% util).  On x86 the
	 * guest-WB / host-WB / GPU-DMA views of the same memfd are cache-coherent
	 * (DMA snoops), so WB is correct.  nvidia0/DRM/modeset mmaps are real
	 * BAR/MMIO (VM_IO) and MUST stay write-combining — a WB mapping of the
	 * doorbell BAR would leave the ring store in cache and never reach the
	 * device (decode would hang).
	 */
	if (ctx->dev_id == NVKVM_DEV_CTL || ctx->dev_id == NVKVM_DEV_UVM)
		vma->vm_page_prot = vm_get_page_prot(vma->vm_flags);
	else
		vma->vm_page_prot = pgprot_writecombine(vma->vm_page_prot);
```
## 4. Guest poll, src/guest/nvkvm_main.c:3358-3397 and evt_deliver :694-710
```c
static __poll_t nvkvm_poll(struct file *filp, poll_table *wait)
{
	struct nvkvm_fd_ctx *ctx = filp->private_data;
	__poll_t events;

	if (!ctx)
		return EPOLLERR;

	poll_wait(filp, &ctx->poll_wq, wait);
	events = atomic_xchg(&ctx->poll_events, 0);

	/* #127: about to block with nothing pending — ask the host to relay this
	 * os-event fd's readiness over VQ_EVT, so a CUDA blocking-sync wait
	 * (CU_CTX_SCHED_BLOCKING_SYNC, blocking cuEventSynchronize, NCCL) wakes
	 * promptly instead of eating libnvidia's ~18ms poll-timeout fallback.
	 * One-shot: the stub disarms after firing and nvkvm_evt_deliver clears
	 * poll_armed, so the next wait re-arms.  The arm is a fast control-plane
	 * round-trip done at most once per wait. */
	if (!events && ctx->handle_id && ctx->session &&
	    ctx->session->isolate_id &&
	    atomic_cmpxchg(&ctx->poll_armed, 0, 1) == 0) {
		/*
		 * PUT poll_armed BACK IF THE ARM DID NOT TAKE.  The cmpxchg above
		 * claims the flag BEFORE the request goes out (so a completion
		 * cannot be missed), which means a failed request leaves it set
		 * with nothing on the host that will ever clear it -- and
		 * nvkvm_evt_deliver() is the only other writer.  The fd is then
		 * pinned to the ~18 ms libnvidia poll-timeout fallback for the rest
		 * of its life, from one transient failure.
		 *
		 * This is the same silent-permanent-fallback shape as the missing
		 * tx_done cases documented in nvkvm_virtio.c: nothing FAILS, so
		 * nothing is reported -- the fast wakeup simply stops existing.
		 * That one went unnoticed across three driver versions.
		 */
		if (nvkvm_virtio_poll_arm(ctx->session->isolate_id,
					  ctx->handle_id, 1))
			atomic_set(&ctx->poll_armed, 0);
	}
	return events;
void nvkvm_evt_deliver(__u32 isolate_id, __u32 handle_id, __u32 events)
{
	struct nvkvm_fd_ctx *ctx;
	unsigned long flags;
	spin_lock_irqsave(&nvkvm_evt_ctx_lock, flags);
	list_for_each_entry(ctx, &nvkvm_evt_ctx_list, evt_node) {
		if (ctx->handle_id == handle_id && ctx->session &&
		    ctx->session->isolate_id == isolate_id) {
			atomic_or((int)events, &ctx->poll_events);
			/* #127: the host's one-shot arm fired; let the next
			 * wait re-arm. */
			atomic_set(&ctx->poll_armed, 0);
			wake_up_interruptible(&ctx->poll_wq);
		}
	}
	spin_unlock_irqrestore(&nvkvm_evt_ctx_lock, flags);
}
```
## 5. Stub poll set, src/stub/nvkvm_stub.c:761-791 and reader loop :3848-3888
```c
#define NVKVM_POLL_MAX 256
static struct fs_mutex poll_lock = FS_MUTEX_INIT;
static int      poll_fds[NVKVM_POLL_MAX];
static uint32_t poll_handles[NVKVM_POLL_MAX];
static int      poll_n;

static void poll_arm(uint32_t handle_id)
{
	int fd = handle_lookup(handle_id);
	if (fd < 0) return;
	fs_mutex_lock(&poll_lock);
	for (int i = 0; i < poll_n; i++)
		if (poll_handles[i] == handle_id) { fs_mutex_unlock(&poll_lock); return; }
	if (poll_n < NVKVM_POLL_MAX) {
		poll_fds[poll_n]     = fd;
		poll_handles[poll_n] = handle_id;
		poll_n++;
	}
	fs_mutex_unlock(&poll_lock);
}

static void poll_disarm(uint32_t handle_id)
{
	fs_mutex_lock(&poll_lock);
	for (int i = 0; i < poll_n; i++)
		if (poll_handles[i] == handle_id) {
			poll_fds[i]     = poll_fds[poll_n - 1];
			poll_handles[i] = poll_handles[poll_n - 1];
			poll_n--;
			break;
		}
		 * case) this is skipped and we block in recvmsg exactly as before —
		 * zero behaviour change for the existing fast path. */
		fs_mutex_lock(&poll_lock);
		int armed = poll_n;
		fs_mutex_unlock(&poll_lock);
		if (armed > 0) {
			struct stub_pollfd pfds[1 + NVKVM_POLL_MAX];
			pfds[0].fd = SOCK_FD; pfds[0].events = STUB_POLLIN; pfds[0].revents = 0;
			int nf = 1;
			fs_mutex_lock(&poll_lock);
			for (int i = 0; i < poll_n && nf <= NVKVM_POLL_MAX; i++) {
				pfds[nf].fd = poll_fds[i];
				pfds[nf].events = STUB_POLLIN;
				pfds[nf].revents = 0;
				nf++;
			}
			fs_mutex_unlock(&poll_lock);
			long pr = stub_ppoll(pfds, (unsigned long)nf);
			if (pr < 0) {
				if (pr == -EINTR) continue;
				break;
			}
			for (int i = 1; i < nf; i++) {
				if (!pfds[i].revents) continue;
				uint32_t h = 0;
				fs_mutex_lock(&poll_lock);
				for (int j = 0; j < poll_n; j++)
					if (poll_fds[j] == pfds[i].fd) { h = poll_handles[j]; break; }
				fs_mutex_unlock(&poll_lock);
				if (h) {
					struct isolate_resp_poll_event ev;
					ev.type      = ISOLATE_RESP_POLL_EVENT;
					ev.handle_id = h;
					ev.revents   = (uint32_t)(unsigned short)pfds[i].revents;
					ev.reserved  = 0;
					locked_send(&ev, sizeof(ev));
					poll_disarm(h);   /* one-shot; guest re-arms on next poll() */
				}
			}
			if (!(pfds[0].revents & STUB_POLLIN))
				continue;   /* only os-events fired; no command to read yet */
```
## 6. QEMU event push with drop, src/qemu/virtio_nvgpu.c:803-827; guest buffer count src/guest/nvkvm_virtio.c:442
```c
static void nvkvm_evt_push_bh(void *opaque)
{
	struct nvkvm_evt_push *p = opaque;
	VirtQueueElement *elem = virtqueue_pop(p->nv->vq_evt, sizeof(*elem));
	if (elem) {
		struct nvkvm_evt_poll msg = {
			.isolate_id = cpu_to_le32(p->isolate_id),
			.handle_id  = cpu_to_le32(p->handle_id),
			.events     = cpu_to_le32(p->revents),
			.type       = cpu_to_le32(NVKVM_EVT_TYPE_POLL),
		};
		virtqueue_push(p->nv->vq_evt, elem,
			       iov_from_buf(elem->in_sg, elem->in_num, 0,
					    &msg, sizeof(msg)));
		virtio_notify(VIRTIO_DEVICE(p->nv), p->nv->vq_evt);
		g_free(elem);
	} else {
		/* No pre-posted evt buffer free right now.  The guest re-arms its
		 * poll and the still-readable host fd re-fires, so this is
		 * recoverable (one missed wake, not a lost completion). */
		NVKVM_DBG("nvkvm: vq_evt full, dropped poll-event iso=%u h=%u\n",
			  p->isolate_id, p->handle_id);
	}
	g_free(p);
}
 * libnvidia-* spins on a ~18 ms poll-timeout-then-recheck (NVENC throughput). */
```
## 7. Sender stall positions (mode of frame counter, wchar) from evidence/phase-c/*/*/sender.trace
```
./native115/cuda115b/sender.trace samples_at_mode=173 frame=605 rchar=1882126539 wchar=13631613
./native115/cuda115/sender.trace samples_at_mode=1 frame=162 rchar=504219338 wchar=3407997
./native115/relay115b/sender.trace samples_at_mode=1 frame=140 rchar=435790246 wchar=3145853
./native115/relay115/sender.trace samples_at_mode=185 frame=462 rchar=1437339240 wchar=9961597
./trace114/dual114/sender.trace samples_at_mode=168 frame=712 rchar=2214940074 wchar=16253053
./trace114/head114/sender.trace samples_at_mode=129 frame=1717 rchar=5340891046 wchar=41418877
./trace114/single114b/sender.trace samples_at_mode=107 frame=1717 rchar=5340891192 wchar=41418877
./trace114/single114/sender.trace samples_at_mode=1 frame=166 rchar=516660842 wchar=3932285
./trace114/soft114b/sender.trace samples_at_mode=1 frame=164 rchar=510440138 wchar=3407997
./trace114/soft114/sender.trace samples_at_mode=1 frame=162 rchar=504219387 wchar=3670141
```
## 8. Receiver rchar freeze durations, evidence/phase-c/trace114/*/receiver.trace (250 ms sampling)
```
dual114 rchar frozen 54.89 s (from t=9.83, frame 564)
head114 rchar frozen 54.32 s (from t=17.78, frame 1419)
single114b rchar frozen 27.08 s (from t=26.32, frame 1684)
TCP backoff grid with initial RTO R: recovery at (2^k - 1) * R. 27.08/127 = 0.2132; 54.32/255 = 0.2130; 54.89/255 = 0.2153
```
## 9. head114: key events kept arriving at the desktop during the receiver freeze (freeze 1797430729.9 to 1797430784.3)
```
sent 9 65307 0 1797430725.9567604
sent 10 65307 1 1797430729.9217167
sent 11 65307 0 1797430729.9613032
sent 12 65307 1 1797430731.9196012
sent 13 65307 0 1797430731.9643393
sent 14 65307 1 1797430735.9161432
sent 15 65307 0 1797430735.9557767
sent 16 65307 1 1797430737.9157865
sent 17 65307 0 1797430737.955854
sent 18 65307 1 1797430741.9158776
sent 19 65307 0 1797430741.9557781
sent 20 65307 1 1797430743.915806
sent 21 65307 0 1797430743.9558682
sent 22 65307 1 1797430747.9158437
sent 23 65307 0 1797430747.9558535
```
## 10. mix116 encoder thread states, evidence/phase-c/local116/mix116/encoder/stall.log
```
1797432158.326290260
    TID COMMAND         WCHAN                                        ELAPSED     TIME
  57865 ffmpeg          futex_wait_queue                               01:09 00:00:00
  57867 av:h264:df0     futex_wait_queue                               01:09 00:00:02
  57868 av:h264:df1     futex_wait_queue                               01:09 00:00:00
  57869 av:h264:df2     futex_wait_queue                               01:09 00:00:00
  57870 enc0:0:h264_nve do_sys_poll                                    01:09 00:00:02
  57871 vf#0:0          futex_wait_queue                               01:09 00:00:00
  57872 dec0:0:h264     futex_wait_queue                               01:09 00:00:00
  57873 dmx0:mpegts     futex_wait_queue                               01:09 00:00:00
  57874 vf#0:0          futex_wait_queue                               01:09 00:00:00
  57875 vf#0:0          futex_wait_queue                               01:09 00:00:00
  57876 cuda00001c00008 do_sys_poll                                    01:09 00:00:00
  57879 vf#0:0          futex_wait_queue                               01:09 00:00:00
  57880 cuda-EvtHandlr  do_sys_poll                                    01:09 00:00:00
  57881 vf#0:0          do_sys_poll                                    01:09 00:00:00
  57882 vf#0:0          futex_wait_queue                               01:09 00:00:00
  57883 vf#0:0          futex_wait_queue                               01:09 00:00:00
  57884 mux0:null       futex_wait_queue                               01:09 00:00:00
rchar: 33944653
wchar: 30404
syscr: 1436
syscw: 252
read_bytes: 0
write_bytes: 4096
cancelled_write_bytes: 0
utilization.encoder [%], memory.used [MiB]
0 %, 272 MiB
```
## 11. Private link definition, evidence/phase-c/stream72/network.py:38-39
```
    cmd('netdev_add',type='stream',id='stream72',server=vm=='999045',addr=dict(type='unix',path=str(Path.cwd()/'wire.sock')))
    cmd('device_add',driver='virtio-net-pci',bus='pci.0',id='nic72',netdev='stream72',mac='52:54:00:72:00:'+vm[-2:])
```
