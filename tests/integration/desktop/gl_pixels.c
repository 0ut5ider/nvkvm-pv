// ABOUTME: Compare direct and buffer-backed OpenGL pixel reads without a browser.
// ABOUTME: Match the WebGL canvas dimensions, sample location and alternating colors.
#define GL_GLEXT_PROTOTYPES
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GL/gl.h>
#include <stdio.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "Failed %s\n", #expr); return 1; } } while (0)

static int matches(const unsigned char *p, int red)
{
    return p[0] == red && (p[1] == 127 || p[1] == 128) &&
           p[2] == 255 - red && p[3] == 255;
}

int main(void)
{
    PFNEGLQUERYDEVICESEXTPROC devices =
        (PFNEGLQUERYDEVICESEXTPROC)eglGetProcAddress("eglQueryDevicesEXT");
    EGLDeviceEXT device;
    EGLint count;
    CHECK(devices && devices(1, &device, &count) && count == 1);
    EGLDisplay display = eglGetPlatformDisplay(EGL_PLATFORM_DEVICE_EXT, device, NULL);
    CHECK(eglInitialize(display, NULL, NULL));
    CHECK(eglBindAPI(EGL_OPENGL_API));
    EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
                      EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT, EGL_NONE};
    EGLConfig config;
    CHECK(eglChooseConfig(display, attrs, &config, 1, &count) && count == 1);
    EGLContext ctx = eglCreateContext(display, config, EGL_NO_CONTEXT, NULL);
    CHECK(ctx != EGL_NO_CONTEXT);
    CHECK(eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, ctx));
    const char *renderer = (const char *)glGetString(GL_RENDERER);
    CHECK(renderer && strstr(renderer, "NVIDIA"));
    printf("%s %s\n", renderer, glGetString(GL_VERSION));

    GLuint fb, rb, pack;
    glGenFramebuffers(1, &fb);
    glBindFramebuffer(GL_FRAMEBUFFER, fb);
    glGenRenderbuffers(1, &rb);
    glBindRenderbuffer(GL_RENDERBUFFER, rb);
    glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8, 640, 320);
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, rb);
    CHECK(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
    glGenBuffers(1, &pack);
    int failures = 0;
    for (int mode = 0; mode < 2; mode++) {
        int passed = 0;
        glBindBuffer(GL_PIXEL_PACK_BUFFER, mode ? pack : 0);
        if (mode)
            glBufferData(GL_PIXEL_PACK_BUFFER, 4, NULL, GL_STREAM_READ);
        for (int i = 0; i < 32; i++) {
            unsigned char p[4] = {0};
            glClearColor(i % 2, 0.5f, 1 - i % 2, 1);
            glClear(GL_COLOR_BUFFER_BIT);
            glReadPixels(300, 150, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, mode ? NULL : p);
            if (mode) {
                void *data = glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, 4, GL_MAP_READ_BIT);
                CHECK(data);
                memcpy(p, data, 4);
                CHECK(glUnmapBuffer(GL_PIXEL_PACK_BUFFER));
            }
            CHECK(glGetError() == GL_NO_ERROR);
            if (matches(p, 255 * (i % 2)))
                passed++;
            else
                printf("frame %d got %u,%u,%u,%u\n", i, p[0], p[1], p[2], p[3]);
        }
        printf("%s %d/32\n", mode ? "pack buffer" : "direct", passed);
        failures += 32 - passed;
    }
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(display, ctx);
    eglTerminate(display);
    return failures != 0;
}
