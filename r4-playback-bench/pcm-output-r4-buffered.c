/* R4-only candidate: bounded 500ms startup PCM buffer before ALSA opens.
 * S16_LE stereo 48000Hz; no microphone, credentials, network or firmware.
 * Does not suppress EPIPE or claim audibility: drain receipt only on clean drain.
 * For host-only validation first; NOT a device replacement or installed binary.
 */
#define _POSIX_C_SOURCE 200809L
#include <dlfcn.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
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
    a->lib=dlopen("libasound.so.2",RTLD_NOW|RTLD_LOCAL);
    if (!a->lib) a->lib=dlopen("libasound.so",RTLD_NOW|RTLD_LOCAL);
    if (!a->lib) return -1;
#define LOAD(f,s) do { *(void **)(&a->f)=dlsym(a->lib,s); if (!a->f) return -1; } while (0)
    LOAD(open,"snd_pcm_open"); LOAD(params,"snd_pcm_set_params");
    LOAD(write,"snd_pcm_writei"); LOAD(drain,"snd_pcm_drain");
    LOAD(drop,"snd_pcm_drop"); LOAD(close,"snd_pcm_close");
    LOAD(error,"snd_strerror");
#undef LOAD
    return 0;
}
enum { BLOCK=19200, STARTUP=96000 }; /* 100ms and 500ms respectively */
static int write_all(struct alsa *a,snd_pcm_t *pcm,const unsigned char *b,size_t bytes,size_t *accepted) {
    if (bytes%4) return -EINVAL;
    size_t offset=0,frames=bytes/4;
    while (offset<frames) {
        size_t remain=frames-offset;
        if (remain>BLOCK/4) remain=BLOCK/4;
        long n=a->write(pcm,b+offset*4,remain);
        if (n<=0 || (unsigned long)n>remain) return n<0?(int)n:-EIO;
        offset+=(size_t)n;
        *accepted+=(size_t)n;
    }
    return 0;
}
static int play(struct alsa *a,FILE *in,const char *device,int streaming,size_t expected) {
    snd_pcm_t *pcm=NULL;
    unsigned char *prefix=malloc(STARTUP);
    unsigned char block[BLOCK];
    size_t accepted=0,bytes=0,prefix_bytes=0;
    int rc=-EIO;
    const char *stage="prebuffer";
    const size_t max_bytes=(size_t)48000u*4u*60u;
    if (!prefix) { fprintf(stderr,"R4_PLAYBACK_ERROR=out_of_memory\n"); return 1; }
    size_t target=streaming?STARTUP:(expected*4<STARTUP?expected*4:STARTUP);
    prefix_bytes=fread(prefix,1,target,in);
    if (ferror(in)||prefix_bytes==0||prefix_bytes%4||(!streaming&&prefix_bytes!=target)) goto fail;
    bytes+=prefix_bytes;
    /* Do not claim hardware is open while waiting for initial 500ms/EOF. */
    stage="open";
    rc=a->open(&pcm,device,0,0);
    if (rc<0) goto fail;
    stage="params";
    rc=a->params(pcm,2,3,2,48000,0,100000);
    if (rc<0) goto fail;
    stage="write";
    rc=write_all(a,pcm,prefix,prefix_bytes,&accepted);
    if (rc<0) goto fail;
    free(prefix); prefix=NULL;
    for (;;) {
        size_t want=BLOCK;
        if (!streaming && expected*4-bytes<want) want=expected*4-bytes;
        if (!want) break;
        size_t n=fread(block,1,want,in);
        stage="input";
        if (ferror(in)||n%4||(!streaming&&n!=want)) {rc=-EIO;goto fail;}
        if (!n) break;
        if (n>max_bytes-bytes) {rc=-EFBIG;goto fail;}
        bytes+=n;
        stage="write";
        rc=write_all(a,pcm,block,n,&accepted);
        if (rc<0) goto fail;
    }
    stage="input";
    if (!streaming && (bytes!=expected*4 || fgetc(in)!=EOF)) {rc=-EIO;goto fail;}
    if (streaming && bytes>max_bytes) {rc=-EFBIG;goto fail;}
    stage="drain";
    rc=a->drain(pcm);
    if (rc<0) goto fail;
    stage="close";
    rc=a->close(pcm); pcm=NULL;
    if (rc<0) goto fail;
    printf("PCM_PLAYBACK_DRAINED_FRAMES=%zu\n",accepted);
    return 0;
fail:
    fprintf(stderr,"R4_PLAYBACK_FAILURE_STAGE=%s RC=%d FRAMES_ACCEPTED=%zu\n",stage,rc,accepted);
    fprintf(stderr,"ALSA playback: %s\n",a->error(rc));
    if (pcm) { a->drop(pcm); a->close(pcm); }
    free(prefix);
    return 1;
}
int main(int argc,char **argv) {
    int streaming=argc==3&&!strcmp(argv[1],"--play-stdin");
    int file_mode=argc==4&&!strcmp(argv[1],"--play-file");
    if ((!streaming&&!file_mode)||(strcmp(argv[2],"default")&&strcmp(argv[2],"null"))) {
        fprintf(stderr,"usage: pcm-output --play-stdin default|null | --play-file default|null FILE.pcm\n");
        return 2;
    }
    FILE *f=streaming?stdin:fopen(argv[3],"rb");
    if (!f) {perror("file");return 1;}
    size_t expected=0;
    if (file_mode) {
        struct stat st;
        if (fstat(fileno(f),&st)||!S_ISREG(st.st_mode)||st.st_size<=0||
            st.st_size%4||st.st_size>(off_t)48000*4*60) {
            fprintf(stderr,"invalid PCM file\n");fclose(f);return 1;
        }
        expected=(size_t)st.st_size/4;
    }
    alarm(90);
    struct alsa a={0};
    if (load(&a)) {
        fprintf(stderr,"ALSA library unavailable\n");
        if (a.lib) dlclose(a.lib);
        fclose(f);return 1;
    }
    int result=play(&a,f,argv[2],streaming,expected);
    dlclose(a.lib);fclose(f);alarm(0);
    return result;
}
