// ABOUTME: Vary FIFO or commit timing in a private headless Mutter test.
// ABOUTME: Preserve the compositor's normal global lifetime in both test arms.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wayland-server-core.h>

struct wl_global *wl_global_create(struct wl_display *display,
                                  const struct wl_interface *interface,
                                  int version, void *data,
                                  wl_global_bind_func_t bind)
{
    __typeof__(&wl_global_create) create = dlsym(RTLD_NEXT, "wl_global_create");
    if (!create)
        abort();
    struct wl_global *global = create(display, interface, version, data, bind);
    const char *mode = getenv("TEST_FIFO");
    if (!global || !mode)
        return global;
    const char *target = !strcmp(mode, "no-timing")
        ? "wp_commit_timing_manager_v1" : "wp_fifo_manager_v1";
    if (!strcmp(interface->name, target)) {
        if (!strcmp(mode, "off") || !strcmp(mode, "no-timing"))
            wl_global_remove(global);
        fprintf(stderr, "TEST_FIFO=%s\n", mode);
    }
    return global;
}
