// ABOUTME: Keep the per-VM client limit on live handles across isolate restarts.
// ABOUTME: The caller holds the device client lock for every operation.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define NVKVM_CLIENT_ALLOWLIST_MAX 8192

typedef struct {
	struct {
		uint32_t handle;
		uint32_t owner;
	} entries[NVKVM_CLIENT_ALLOWLIST_MAX];
	uint32_t count;
} NvkvmClients;

static inline bool nvkvm_clients_has(const NvkvmClients *c, uint32_t handle)
{
	for (uint32_t i = 0; i < c->count; i++)
		if (c->entries[i].handle == handle)
			return true;
	return false;
}

static inline void nvkvm_clients_add(NvkvmClients *c, uint32_t owner, uint32_t handle)
{
	if (!handle || handle == UINT32_MAX || c->count == NVKVM_CLIENT_ALLOWLIST_MAX ||
	    nvkvm_clients_has(c, handle))
		return;
	c->entries[c->count].handle = handle;
	c->entries[c->count++].owner = owner;
}

static inline void nvkvm_clients_free(NvkvmClients *c, uint32_t client, uint32_t object)
{
	if (object != client)
		return;
	for (uint32_t i = 0; i < c->count; i++) {
		if (c->entries[i].handle == client) {
			c->entries[i] = c->entries[--c->count];
			return;
		}
	}
}

static inline void nvkvm_clients_exit(NvkvmClients *c, uint32_t owner)
{
	for (uint32_t i = c->count; i > 0; i--)
		if (c->entries[i - 1].owner == owner)
			c->entries[i - 1] = c->entries[--c->count];
}
