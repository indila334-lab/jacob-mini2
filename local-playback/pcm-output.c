/* Standalone playback of an explicitly supplied local PCM file or stdin stream.
 * No microphone, network, credentials, service or firmware operations.
 * S16_LE stereo 48000 Hz; success requires ALSA drain to succeed.
 */
#define _POSIX_C_SOURCE 200809L
#include <dlfcn.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

typedef struct _snd_pcm snd_pcm_t;
struct alsa {
    void *lib;
    int (*open)(snd_pcm_t **, const char *, int, int);
    int (*params)(snd_pcm_t *, int, int, unsigned, unsigned, int, unsigned);
    long (*write)(snd_pcm_t *, const void *, unsigned long);
    int (*drain)(snd_pcm_t *);
    int (*drop)(snd_pcm_t *);
    int (*close)(snd_pcm_t *);
    const char *(*error)(int);
};
static int load(struct alsa *a) {
    a->lib = dlopen("libasound.so.2", RTLD_NOW | RTLD_LOCAL);
    if (!a->lib) a->lib = dlopen("libasound.so", RTLD_NOW | RTLD_LOCAL);
    if (!a->lib) return -1;
#define LOAD(member, symbol) do { *(void **)(&a->member) = dlsym(a->lib, symbol); if (!a->member) return -1; } while (0)
    LOAD(open, "snd_pcm_open");
    LOAD(params, "snd_pcm_set_params");
    LOAD(write, "snd_pcm_writei");
    LOAD(drain, "snd_pcm_drain");
    LOAD(drop, "snd_pcm_drop");
    LOAD(close, "snd_pcm_close");
    LOAD(error, "snd_strerror");
#undef LOAD
    return 0;
}
static int play(struct alsa *a, FILE *in, const char *device, size_t expected, int streaming) {
    snd_pcm_t *pcm = NULL;
    int rc = 0;
    unsigned char buf[19200];
    const size_t max_frames = 48000u*60u;
    size_t frames = 0;
    for (;;) {
        /* Small chunks give streaming input a bounded buffering overhead. */
        size_t want = sizeof(buf);
        if (!streaming && expected-frames < want/4) want = (expected-frames)*4;
        if (!want) break;
        size_t bytes = fread(buf, 1, want, in);
        if (ferror(in) || bytes % 4) { rc = -EIO; goto fail; }
        if (!bytes) {
            if (!streaming) { rc = -EIO; goto fail; }
            break;
        }
        size_t count = bytes/4;
        if (count > max_frames-frames) { rc = -EFBIG; goto fail; }
        if (!streaming && bytes != want) { rc = -EIO; goto fail; }
        /* Do not acquire playback hardware while waiting for the first PCM. */
        if (!pcm) {
            rc = a->open(&pcm, device, 0, 0);
            if (rc < 0) { fprintf(stderr, "ALSA open: %s\n", a->error(rc)); return 1; }
            /* S16_LE=2, RW_INTERLEAVED=3, stereo, 48 kHz, 100 ms latency. */
            rc = a->params(pcm, 2, 3, 2, 48000, 0, 100000);
            if (rc < 0) goto fail;
        }
        size_t off = 0;
        while (off < count) {
            long n = a->write(pcm, buf + off*4, count - off);
            if (n <= 0 || (unsigned long)n > count - off) { rc = n < 0 ? (int)n : -EIO; goto fail; }
            off += (size_t)n;
        }
        frames += count;
    }
    if (!frames || (!streaming && (frames != expected || fgetc(in) != EOF)) || ferror(in)) { rc = -EIO; goto fail; }
    rc = a->drain(pcm);
    if (rc < 0) goto fail;
    rc = a->close(pcm);
    if (rc < 0) { fprintf(stderr, "ALSA close: %s\n", a->error(rc)); return 1; }
    printf("PCM_PLAYBACK_DRAINED_FRAMES=%zu\n", frames);
    return 0;
fail:
    fprintf(stderr, "ALSA playback: %s\n", a->error(rc));
    if (pcm) { a->drop(pcm); a->close(pcm); }
    return 1;
}
int main(int argc, char **argv) {
    int streaming = argc == 3 && !strcmp(argv[1], "--play-stdin");
    int file_mode = argc == 4 && !strcmp(argv[1], "--play-file");
    if ((!streaming && !file_mode) ||
        (strcmp(argv[2], "default") && strcmp(argv[2], "null"))) {
        fprintf(stderr, "usage: pcm-output --play-file default|null FILE.pcm | --play-stdin default|null\n");
        return 2;
    }
    FILE *f = streaming ? stdin : fopen(argv[3], "rb");
    if (!f) { perror("file"); return 1; }
    size_t expected = 0;
    if (file_mode) {
        struct stat st;
        if (fstat(fileno(f), &st) || !S_ISREG(st.st_mode) || st.st_size <= 0 ||
            st.st_size % 4 || st.st_size > 48000L*4*60) {
            fprintf(stderr, "invalid PCM file\n"); fclose(f); return 1;
        }
        expected = (size_t)st.st_size/4;
    }
    /* Standalone, foreground-only process with a finite outer deadline. */
    alarm(90);
    struct alsa a = {0};
    if (load(&a)) { fprintf(stderr, "ALSA library unavailable\n"); if (a.lib) dlclose(a.lib); fclose(f); return 1; }
    int result = play(&a, f, argv[2], expected, streaming);
    dlclose(a.lib); fclose(f); alarm(0);
    return result;
}
