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

static int triangle(void)
{
    const char *vertex =
        "#version 330 core\n"
        "uniform float direction;\n"
        "void main() {\n"
        "  vec2 p = vec2(gl_VertexID == 1 ? 1.0 : -1.0,\n"
        "                gl_VertexID == 2 ? 1.0 : -1.0);\n"
        "  gl_Position = vec4(direction * p.x, p.y, 0, 1);\n"
        "}\n";
    const char *fragment =
        "#version 330 core\n"
        "out vec4 color;\n"
        "void main() { color = vec4(1, 0, 0, 1); }\n";
    GLuint program = glCreateProgram();
    const char *sources[] = {vertex, fragment};
    for (int i = 0; i < 2; i++) {
        GLuint shader = glCreateShader(i ? GL_FRAGMENT_SHADER : GL_VERTEX_SHADER);
        glShaderSource(shader, 1, &sources[i], NULL);
        glCompileShader(shader);
        GLint compiled;
        glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
        if (!compiled) {
            char log[1024] = {0};
            glGetShaderInfoLog(shader, sizeof(log), NULL, log);
            fprintf(stderr, "%s\n", log);
            return 1;
        }
        glAttachShader(program, shader);
        glDeleteShader(shader);
    }
    glLinkProgram(program);
    GLint linked;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    CHECK(linked);
    glUseProgram(program);
    GLint direction = glGetUniformLocation(program, "direction");
    CHECK(direction >= 0);
    GLuint vao;
    glGenVertexArrays(1, &vao);
    glBindVertexArray(vao);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    enum { side = 128 };
    unsigned char pixels[side][side][4];
    glViewport(0, 0, side, side);
    glClearColor(0, 0, 1, 1);
    int checked = 0;
    for (int frame = 0; frame < 2; frame++) {
        glClear(GL_COLOR_BUFFER_BIT);
        glUniform1f(direction, frame ? -1 : 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glReadPixels(0, 0, side, side, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
        CHECK(glGetError() == GL_NO_ERROR);
        for (int y = 0; y < side; y++) {
            for (int x = 0; x < side; x++) {
                int sum = (frame ? side - 1 - x : x) + y;
                // Ignore pixel centres exactly on the diagonal.
                if (sum == side - 1)
                    continue;
                int red = sum < side - 1 ? 255 : 0;
                const unsigned char *p = pixels[y][x];
                if (p[0] != red || p[1] || p[2] != 255 - red || p[3] != 255) {
                    fprintf(stderr, "frame %d pixel %d,%d got %u,%u,%u,%u\n",
                            frame, x, y, p[0], p[1], p[2], p[3]);
                    return 1;
                }
                checked++;
            }
        }
    }
    printf("triangle pixels %d verified\n", checked);
    return 0;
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
    failures += triangle();
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(display, ctx);
    eglTerminate(display);
    return failures != 0;
}
