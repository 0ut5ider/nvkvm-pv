// ABOUTME: Check that poll events waiting for a vq_evt buffer are kept, merged and ordered.
// ABOUTME: Models the guest posting no buffers, then one buffer at a time.
#include <assert.h>
#include <stdio.h>
#include "nvkvm_evt_queue.h"

int main(void)
{
    NvkvmEvtQueue q = {0};
    /* 300 distinct handles arrive while the guest has no free buffer. */
    for (uint32_t h = 1; h <= 300; h++)
        assert(nvkvm_evt_queue_add(&q, (NvkvmEvt){7, h, 1}));
    assert(q.len == 300);
    /* A second event for a waiting handle merges instead of queueing twice. */
    assert(nvkvm_evt_queue_add(&q, (NvkvmEvt){7, 5, 2}));
    assert(nvkvm_evt_queue_add(&q, (NvkvmEvt){8, 5, 4}));
    assert(q.len == 301);
    /* Buffers come back one at a time: every handle is delivered, oldest first. */
    for (uint32_t h = 1; h <= 300; h++) {
        NvkvmEvt e = nvkvm_evt_queue_front(&q);
        assert(e.isolate_id == 7 && e.handle_id == h);
        assert(e.revents == (h == 5 ? 3u : 1u));
        nvkvm_evt_queue_pop(&q);
    }
    NvkvmEvt last = nvkvm_evt_queue_front(&q);
    assert(last.isolate_id == 8 && last.handle_id == 5 && last.revents == 4);
    nvkvm_evt_queue_pop(&q);
    assert(q.len == 0);
    /* After delivery the same handle queues again: one wakeup per arm. */
    assert(nvkvm_evt_queue_add(&q, (NvkvmEvt){7, 5, 1}));
    assert(q.len == 1);
    nvkvm_evt_queue_free(&q);
    assert(!q.items && !q.len);
    puts("test_evt_queue passed");
}
