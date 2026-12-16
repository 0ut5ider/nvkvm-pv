// ABOUTME: Hold poll events that found no free vq_evt buffer until the guest posts one.
// ABOUTME: One entry per (isolate, handle); a repeat event merges its revents into it.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/*
 * A poll event must never be dropped (#127).  The stub disarms the host fd
 * when it sends the event, and the guest re-arms only after the event clears
 * poll_armed, so a dropped event leaves that fd without a fast wakeup for the
 * rest of its life.  Each armed fd fires once before it is re-armed, so the
 * queue is bounded by the number of armed fds; it grows instead of refusing.
 */
typedef struct {
	uint32_t isolate_id;
	uint32_t handle_id;
	uint32_t revents;
} NvkvmEvt;

typedef struct {
	NvkvmEvt *items;
	uint32_t  len;
	uint32_t  cap;
} NvkvmEvtQueue;

/* Returns false only when memory for a new entry cannot be allocated. */
static inline bool nvkvm_evt_queue_add(NvkvmEvtQueue *q, NvkvmEvt evt)
{
	for (uint32_t i = 0; i < q->len; i++) {
		if (q->items[i].isolate_id == evt.isolate_id &&
		    q->items[i].handle_id == evt.handle_id) {
			q->items[i].revents |= evt.revents;
			return true;
		}
	}
	if (q->len == q->cap) {
		uint32_t cap = q->cap ? q->cap * 2 : 64;
		NvkvmEvt *items = realloc(q->items, cap * sizeof(*items));
		if (!items)
			return false;
		q->items = items;
		q->cap = cap;
	}
	q->items[q->len++] = evt;
	return true;
}

/* The oldest waiting event; only valid while q->len > 0. */
static inline NvkvmEvt nvkvm_evt_queue_front(const NvkvmEvtQueue *q)
{
	return q->items[0];
}

static inline void nvkvm_evt_queue_pop(NvkvmEvtQueue *q)
{
	memmove(q->items, q->items + 1, (size_t)(q->len - 1) * sizeof(*q->items));
	q->len--;
}

static inline void nvkvm_evt_queue_free(NvkvmEvtQueue *q)
{
	free(q->items);
	q->items = NULL;
	q->len = q->cap = 0;
}
