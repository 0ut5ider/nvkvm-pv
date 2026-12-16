// ABOUTME: Feed a private stereo PCM FIFO to one Weston FreeRDP connection.
// ABOUTME: Run audio writes on the compositor loop after format negotiation.
#include <fcntl.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>
#include <libweston/libweston.h>
#include <freerdp/server/rdpsnd.h>

void *trial_sound_start(struct weston_compositor *c, void *vcm);
void trial_sound_stop(void *data);

struct playback {
    RdpsndServerContext *sound;
    struct wl_event_source *source;
    atomic_bool ready;
    int fd;
    size_t frames;
};

static void activate(RdpsndServerContext *sound)
{
    struct playback *p = sound->data;
    for (UINT16 i = 0; i < sound->num_client_formats; i++) {
        AUDIO_FORMAT *fmt = &sound->client_formats[i];
        if (fmt->wFormatTag == WAVE_FORMAT_PCM && fmt->nChannels == 2 &&
            fmt->nSamplesPerSec == 48000 && fmt->wBitsPerSample == 16 &&
            sound->SelectFormat(sound, i) == 0) {
            atomic_store(&p->ready, true);
            return;
        }
    }
}

static int consume(int fd, uint32_t mask, void *data)
{
    struct playback *p = data;
    int16_t samples[1920];
    ssize_t bytes = read(fd, samples, sizeof(samples));
    if (bytes > 0 && atomic_load(&p->ready)) {
        size_t frames = bytes / 4;
        /* The FIFO already carries the negotiated signed PCM format. */
        RdpsndServerContext *s = p->sound;
        UINT32 ms = p->frames / 48;
        if (bytes % 4 || s->SendSamples2(s, s->selected_client_format,
                                        samples, bytes, (UINT16)ms, ms))
            atomic_store(&p->ready, false);
        else
            p->frames += frames;
    }
    return 0;
}

void trial_sound_stop(void *data)
{
    struct playback *p = data;
    if (p->source)
        wl_event_source_remove(p->source);
    if (p->fd >= 0)
        close(p->fd);
    rdpsnd_server_context_free(p->sound);
    weston_log("Trial sound frames %zu\n", p->frames);
    free(p);
}

void *trial_sound_start(struct weston_compositor *c, void *vcm)
{
    struct stat st;
    struct playback *p = calloc(1, sizeof(*p));
    if (!p)
        return NULL;
    atomic_init(&p->ready, false);
    p->fd = open("playback.fifo", O_RDWR | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (p->fd < 0 || fstat(p->fd, &st) || !S_ISFIFO(st.st_mode))
        goto fail;
    RdpsndServerContext *sound = p->sound = rdpsnd_server_context_new(vcm);
    if (!sound)
        goto fail;
    sound->data = p;
    sound->server_formats = calloc(1, sizeof(AUDIO_FORMAT));
    if (!sound->server_formats)
        goto fail;
    sound->num_server_formats = 1;
    sound->src_format = sound->server_formats;
    *sound->src_format = (AUDIO_FORMAT){
        .wFormatTag = WAVE_FORMAT_PCM, .nChannels = 2,
        .nSamplesPerSec = 48000, .nAvgBytesPerSec = 192000,
        .nBlockAlign = 4, .wBitsPerSample = 16
    };
    sound->latency = 20;
    sound->Activated = activate;
    if (sound->Initialize(sound, TRUE))
        goto fail;
    p->source = wl_event_loop_add_fd(wl_display_get_event_loop(c->wl_display),
                                     p->fd, WL_EVENT_READABLE, consume, p);
    if (p->source)
        return p;
fail:
    trial_sound_stop(p);
    return NULL;
}
