// ABOUTME: Vary FIFO protocol availability in a private headless Mutter test.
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
    if (global && mode && !strcmp(interface->name, "wp_fifo_manager_v1")) {
        if (!strcmp(mode, "off"))
            wl_global_remove(global);
        fprintf(stderr, "TEST_FIFO=%s\n", mode);
    }
    return global;
}
