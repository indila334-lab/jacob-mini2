/* Host-only deterministic ALSA API stub. Never opens actual sound devices. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct _snd_pcm { long long last_write_ms; size_t frames; } snd_pcm_t;
static void trace(const char *event) {
    const char *path = getenv("R4_MOCK_TRACE");
    if (!path) return;
    FILE *f = fopen(path, "a");
    if (f) { fprintf(f, "%s\n", event); fclose(f); }
}
static long long now_ms(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec*1000 + t.tv_nsec/1000000;
}
int snd_pcm_open(snd_pcm_t **p, const char *name, int stream, int mode) {
    (void)name; (void)stream; (void)mode;
    *p = calloc(1,sizeof(**p));
    trace("OPEN");
    return *p ? 0 : -ENOMEM;
}
int snd_pcm_set_params(snd_pcm_t *p, int fmt, int access, unsigned channels,
                       unsigned rate, int soft, unsigned latency) {
    (void)p;(void)fmt;(void)access;(void)channels;(void)rate;(void)soft;(void)latency;
    trace("PARAMS"); return 0;
}
long snd_pcm_writei(snd_pcm_t *p, const void *buf, unsigned long frames) {
    const char *fail = getenv("R4_MOCK_FAIL_WRITE");
    const char *gap = getenv("R4_MOCK_XRUN_AFTER_MS");
    long long t = now_ms();
    if ((fail && !strcmp(fail,"1")) ||
        (gap && p->last_write_ms && t-p->last_write_ms > atol(gap))) {
        trace("WRITE_EPIPE"); return -EPIPE;
    }
    const char *path = getenv("R4_MOCK_PCM_CAPTURE");
    if (path) {
        FILE *f = fopen(path,"ab");
        if (!f) return -EIO;
        size_t n=fwrite(buf,4,frames,f);
        fclose(f);
        if (n != frames) return -EIO;
    }
    p->last_write_ms=t;
    p->frames+=frames;
    trace("WRITE");
    return (long)frames;
}
int snd_pcm_drain(snd_pcm_t *p) {
    (void)p;
    if (getenv("R4_MOCK_FAIL_DRAIN")) { trace("DRAIN_EPIPE"); return -EPIPE; }
    trace("DRAIN_OK"); return 0;
}
int snd_pcm_drop(snd_pcm_t *p) { (void)p; trace("DROP"); return 0; }
int snd_pcm_close(snd_pcm_t *p) { trace("CLOSE"); free(p); return 0; }
const char *snd_strerror(int err) { return err==-EPIPE?"Broken pipe":strerror(-err); }
