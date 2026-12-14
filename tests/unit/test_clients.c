// ABOUTME: Check client slot reuse across explicit frees and isolate exit.
// ABOUTME: Keep another live client registered throughout every cycle.
#include <assert.h>
#include <stdio.h>
#include "nvkvm_clients.h"

int main(void)
{
    NvkvmClients clients = {0};
    nvkvm_clients_add(&clients, 1, 42);
    for (uint32_t i = 100; i < 10100; i++) {
        nvkvm_clients_add(&clients, 2, i);
        assert(nvkvm_clients_has(&clients, i));
        nvkvm_clients_add(&clients, 3, i);
        assert(clients.count == 2);
        nvkvm_clients_exit(&clients, 3);
        assert(nvkvm_clients_has(&clients, i));
        if (i % 2)
            nvkvm_clients_free(&clients, i, i);
        else
            nvkvm_clients_exit(&clients, 2);
        assert(!nvkvm_clients_has(&clients, i));
        assert(nvkvm_clients_has(&clients, 42));
    }
    nvkvm_clients_free(&clients, 42, 43);
    assert(nvkvm_clients_has(&clients, 42));
    nvkvm_clients_exit(&clients, 1);
    assert(!nvkvm_clients_has(&clients, 42));
    nvkvm_clients_add(&clients, 1, 0);
    nvkvm_clients_add(&clients, 1, UINT32_MAX);
    assert(!clients.count);
    for (uint32_t i = 1; i <= NVKVM_CLIENT_ALLOWLIST_MAX; i++)
        nvkvm_clients_add(&clients, 1, i);
    nvkvm_clients_add(&clients, 2, 10000);
    assert(!nvkvm_clients_has(&clients, 10000));
    nvkvm_clients_exit(&clients, 1);
    assert(!clients.count);
    puts("test_clients passed");
}
