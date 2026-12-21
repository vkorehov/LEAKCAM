/* The video image's videos: see video.h. Its log lines keep the "media:" they had in the normal program's pictures'
 * file (tests/test147, test148 and the server's reader of the console know them by it). */
#include "video.h"

#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "audio.h"
#include "bridge.h"
#include "h265.h"
#include "http_post.h"
#include "k_video_comm.h"
#include "leakcam.h"
#include "shot.h"

#define CONNECT_S     20                /* the upload's connection: the BL616's join + the K230's DHCP (test100: <1 s each) */
#define VIDEO_FPS     15                /* the sensors' native mode (vicap_cap.c) */
#define VIDEO_TYPE    "video/x-leakcam-h265"   /* the server's framing (server/video.go): [u32 BE length]
                                                 * [u64 BE the frame's time, us][AU] ...: the real rate, any drop */
#define VIDEO_QUEUE   (2560u << 10)     /* encoded, not yet sent, per camera: past it frames are dropped up to the next
                                         * IDR (vencode). ~2 s at 10 Mbit/s; normal backlog peaks 0.6-2.8 MB
                                         * (tests/test148, test147 2026-12-21). It comes from the page pool beside the
                                         * two H.265 channels. Not more: 8 MB a camera in the video image ended a slow
                                         * link's run with "Memory exhaustion!" and a FATAL, both videos lost
                                         * (2026-12-21, though 33 MB of pages showed free at the start), as 12 MB did in
                                         * the normal image (2026-11-13). Dropped frames are the lesser loss */

struct req {
    char kind[8], base[40], host[48], port[8];
    int cams, photos, gap_ms, secs;
};

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static struct req asked;
static bool asked_new, result_ready;
static char result[32];
static const char *version = "";       /* the build that runs (video_start), in the uploads' X-Image */

/* ---- videos: per camera the H.265 channel and a chunked upload, the frames sent as they are encoded (the server
 * serves them live and writes the MP4 at the end, server/video.go) ---- */

struct vframe {
    struct vframe *next;
    size_t len;                         /* data: [u32 BE length][u64 BE pts us][the access unit]; the length's top
                                         * bit set: an Opus packet (audio.c), the same clock */
    uint8_t data[];
};

struct vcam {
    pthread_t t;
    pthread_mutex_t mu;
    pthread_cond_t cv;
    struct vframe *head, *tail;
    size_t queued, bytes, queued_max;
    int fd, frames, sent, idrs, status, dropped, drops;   /* dropped frames, in how many gaps */
    int audio, audio_lost;              /* Opus packets queued, lost (the queue full) */
    long long enc_us, wait_us, send_us;   /* time in the encoder, waiting for the camera, in send() */
    struct timespec last;
    bool end, failed, running, skipping;   /* skipping: the backlog was full, frames dropped up to the next IDR */
};

/* a camera's uploader: frame after frame to its chunked POST until the end, then the server's answer */
static void *vsend(void *arg)
{
    struct vcam *v = arg;
    for (;;) {
        pthread_mutex_lock(&v->mu);
        while (!v->head && !v->end)
            pthread_cond_wait(&v->cv, &v->mu);
        struct vframe *f = v->head;
        if (f) {
            v->head = f->next;
            if (!v->head)
                v->tail = NULL;
        }
        pthread_mutex_unlock(&v->mu);
        if (!f)
            break;                      /* the end, all sent */
        struct timespec a, b;
        clock_gettime(CLOCK_MONOTONIC, &a);
        bool ok = !v->failed && http_chunk(v->fd, f->data, f->len) == 0;
        clock_gettime(CLOCK_MONOTONIC, &b);
        v->send_us += (b.tv_sec - a.tv_sec) * 1000000LL + (b.tv_nsec - a.tv_nsec) / 1000;
        pthread_mutex_lock(&v->mu);
        v->queued -= f->len;
        if (!ok)
            v->failed = true;
        else if (!(f->data[0] & 0x80))  /* a picture, not an Opus packet */
            v->sent++;
        pthread_mutex_unlock(&v->mu);
        free(f);
    }
    if (v->failed) {                    /* a chunk may be half sent: no end marker after it, the server sees the cut */
        close(v->fd);
        v->status = -2;
    } else {
        v->status = http_end(v->fd);
    }
    return NULL;
}

static struct vcam vc[JOB_CAMS];

/* a camera's frame (shot_kept, shot_stream): encoded, queued for its uploader */
static void vencode(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride, const void *frame,
                    void *ctx)
{
    (void)y;
    (void)uv;
    (void)stride;
    (void)ctx;
    struct vcam *v = &vc[c->slot];
    if (c->slot >= JOB_CAMS || !v->running || c->fw != JOB_W || c->fh != JOB_H)
        return;
    uint8_t *au;
    int idr;
    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    if (v->last.tv_sec)
        v->wait_us += (a.tv_sec - v->last.tv_sec) * 1000000LL + (a.tv_nsec - v->last.tv_nsec) / 1000;
    size_t n = h265_frame((int)c->slot, frame, &au, &idr);
    clock_gettime(CLOCK_MONOTONIC, &b);
    v->enc_us += (b.tv_sec - a.tv_sec) * 1000000LL + (b.tv_nsec - a.tv_nsec) / 1000;
    v->last = b;
    if (!n)
        return;
    struct vframe *f = malloc(sizeof(*f) + 12 + n);
    if (f) {
        uint64_t pts = ((const k_video_frame_info *)frame)->v_frame.pts;   /* the camera's own clock, us */
        if (!v->frames)                 /* against the microphone's (audio.c "first packet"): one clock for both */
            logmsg("media: v%d: first picture time %llu us, monotonic %lld us", c->slot + 1,
                   (unsigned long long)pts, (long long)b.tv_sec * 1000000LL + b.tv_nsec / 1000);
        f->next = NULL;
        f->len = 12 + n;
        for (int i = 0; i < 4; i++)
            f->data[i] = (uint8_t)(n >> (24 - 8 * i));
        for (int i = 0; i < 8; i++)
            f->data[4 + i] = (uint8_t)(pts >> (56 - 8 * i));
        memcpy(f->data + 12, au, n);
    }
    free(au);
    pthread_mutex_lock(&v->mu);
    /* the link slower than the encoder for a while (the backlog at VIDEO_QUEUE: two cameras' 20 Mbit/s against a Wi-Fi
     * dip, test148 2026-11-13, a leak's videos): its frames dropped up to the next IDR (an IDR every second, h265.c),
     * which the queue has room for - a gap in the video, not the video lost. Each frame carries its camera time, the
     * server times the samples by it (server/video.go) */
    if (f && v->queued + f->len > VIDEO_QUEUE && !v->skipping) {
        v->skipping = true;
        v->drops++;
    }
    if (f && v->skipping && idr)
        v->skipping = v->queued + f->len > VIDEO_QUEUE;
    if (f && v->skipping) {
        v->dropped++;
        pthread_mutex_unlock(&v->mu);
        free(f);
        return;
    }
    if (f && !v->failed) {
        if (v->tail)
            v->tail->next = f;
        else
            v->head = f;
        v->tail = f;
        v->queued += f->len;
        if (v->queued > v->queued_max)
            v->queued_max = v->queued;
        v->bytes += n;
        v->frames++;
        v->idrs += idr;
        f = NULL;
        pthread_cond_signal(&v->cv);
    } else {
        v->failed = true;               /* no memory for the frame: this camera's video is lost */
    }
    pthread_mutex_unlock(&v->mu);
    free(f);
}

/* the microphone's packets (audio.c, its thread) into every camera's upload: each video carries the sound */
static void vaudio(const uint8_t *pkt, size_t n, uint64_t us, void *ctx)
{
    (void)ctx;
    for (int c = 0; c < JOB_CAMS; c++) {
        struct vcam *v = &vc[c];
        if (!v->running)
            continue;
        struct vframe *f = malloc(sizeof(*f) + 12 + n);
        pthread_mutex_lock(&v->mu);
        if (f && !v->failed && !v->end && v->frames && v->queued + 12 + n <= VIDEO_QUEUE) {   /* from the first picture */
            f->next = NULL;
            f->len = 12 + n;
            uint32_t len = (uint32_t)n | 0x80000000u;
            for (int i = 0; i < 4; i++)
                f->data[i] = (uint8_t)(len >> (24 - 8 * i));
            for (int i = 0; i < 8; i++)
                f->data[4 + i] = (uint8_t)(us >> (56 - 8 * i));
            memcpy(f->data + 12, pkt, n);
            if (v->tail)
                v->tail->next = f;
            else
                v->head = f;
            v->tail = f;
            v->queued += f->len;
            v->audio++;
            f = NULL;
            pthread_cond_signal(&v->cv);
        } else if (v->frames && !v->end) {
            v->audio_lost++;
        }
        pthread_mutex_unlock(&v->mu);
        free(f);
    }
}

/* the request's videos (one per camera, secs long): the counts of uploaded and failed */
static void videos(const struct req *r, bool net, const struct timespec *t0, int *sent, int *failed)
{
    char what[320];
    int cams = r->cams < JOB_CAMS ? r->cams : JOB_CAMS;
    unsigned frames = (unsigned)r->secs * VIDEO_FPS;
    struct cap_cam *cam;
    shot_lock();
    int n = shot_cams(&cam);            /* the cameras first: their open sets up the pool table the H.265 pools need */
    mem_note("media: cameras open");
    if (n <= 0) {
        shot_unlock();
        logmsg("media: no camera answers");
        *failed += cams;
        return;
    }
    /* the room's light first (the LEDs off): it goes up with each video as a header */
    char sim[256];
    struct shot_run run;
    shot_sim(sim, sizeof(sim));
    shot_probe(cam, n, &run);
    struct timespec now;
    clock_gettime(CLOCK_REALTIME, &now);
    long long taken = now.tv_sec > 1767225600 ? (long long)now.tv_sec * 1000 + now.tv_nsec / 1000000 : 0;
    for (int c = 0; c < cams; c++) {
        struct vcam *v = &vc[c];
        memset(v, 0, sizeof(*v));
        pthread_mutex_init(&v->mu, NULL);
        pthread_cond_init(&v->cv, NULL);
        /* how it is taken, as far as it is known before the first frame (every upload carries its facts: user
         * 2026-12-20): the rate, the encoder, the sound, the room's light at the probe and its flicker, the build */
        char path[80], hdr[400];
        const struct cap_cam *room = NULL;      /* this camera's probe, when it answers */
        for (int i = 0; i < n && run.probed; i++)
            if ((int)cam[i].slot == c)
                room = &cam[i];
        int k = snprintf(hdr, sizeof(hdr), "X-Fps: %d\r\nX-Audio: opus/%d/1\r\nX-Video: h265/%ux%u/%d kbit/s/%d s\r\n"
                         "X-Image: %s\r\nX-Room: probe %s, brightness %u at %.1f ms, flicker %s %.0f Hz %.1f %%, lamps %03x",
                         VIDEO_FPS, AUDIO_RATE, (unsigned)JOB_W, (unsigned)JOB_H, H265_KBPS, r->secs, version,
                         run.probed ? "ok" : "none", room ? room->ambient : 0, room ? room->ambient_exp * 1000 : 0,
                         shot.light[c].flk_rc ? "dark" : shot.light[c].flk.hz > 0 ? "yes" : "steady",
                         shot.light[c].flk.hz, shot.light[c].flk.strength, shot.lamp[c]);
        if (taken && k > 0 && k < (int)sizeof(hdr))   /* the clip's moment: the server's MP4 creation time and X-Taken */
            snprintf(hdr + k, sizeof(hdr) - (size_t)k, "\r\nX-Taken: %lld", taken);
        snprintf(path, sizeof(path), "/v1/media/%s-v%d", r->base, c + 1);
        v->fd = net ? http_open(r->host, r->port, path, VIDEO_TYPE, hdr, CONNECT_S) : -1;
        if (v->fd < 0 || h265_open(c, JOB_W, JOB_H, VIDEO_FPS) != 0) {
            logmsg("media: v%d: %s", c + 1, v->fd < 0 ? "no connection" : "no H.265 channel");
            if (v->fd >= 0)
                http_end(v->fd);
            continue;
        }
        mem_note(c ? "media: H.265 channel 2" : "media: H.265 channel 1");
        v->running = pthread_create(&v->t, NULL, vsend, v) == 0;
        if (!v->running) {
            http_end(v->fd);
            h265_close(c);
        }
    }
    snprintf(what, sizeof(what), "media: video %u frames per camera at %d fps, %d kbit/s", frames, VIDEO_FPS,
             H265_KBPS);
    step(what);
    long long ts = shot_since_ms(t0);
    audio_sink(vaudio, NULL);           /* the sound from each video's first picture (vaudio) */
    /* the first frame as a lit shot's (shot.h), then the stream's, the LEDs on to its end */
    int rc = shot_lights(cam, n, &run);
    cap_light_frames = run.leds ? SHOT_LIT_FRAMES : 0;
    if (rc == 0)
        rc = cap_grab_all(cam, n, 0, SHOT_SETTLE + cap_light_frames, CAP_FRAME_TIMEOUT_MS);
    rc = shot_kept(cam, n, &run, rc, true, vencode, NULL);
    if (rc == 0 && frames > 1)
        rc = shot_stream(cam, n, &run, frames - 1, (unsigned)r->secs * 1000, vencode, NULL);
    audio_sink(NULL, NULL);
    if (rc != 0)
        fatal("media: camera grab failed (%d)", rc);   /* the BL616 ends the capture; a fresh K230 the next time */
    int mask = 0;
    for (int i = 0; i < n; i++)
        mask |= 1 << cam[i].slot;
    logmsg("media: light %s, room %u / %u, frames %u / %u, exposures %.1f / %.1f ms, LEDs %u ms",
           shot.lit[0] || shot.lit[1] ? "LEDs" : "room light", shot.ambient[0], shot.ambient[1], shot.frames[0],
           shot.frames[1], shot.exp[0] * 1000, shot.exp[1] * 1000, shot.led_ms);
    shot_unlock();
    long long te = shot_since_ms(t0);
    for (int c = 0; c < cams; c++) {
        struct vcam *v = &vc[c];
        if (!v->running) {
            (*failed)++;
            continue;
        }
        pthread_mutex_lock(&v->mu);
        v->end = true;
        pthread_cond_signal(&v->cv);
        pthread_mutex_unlock(&v->mu);
        pthread_join(v->t, NULL);
        h265_close(c);
        bool ok = !v->failed && v->status == 200 && (mask & 1 << c) && v->frames > 0;
        snprintf(what, sizeof(what), "media: v%d: %d frames (%d IDR), %d dropped in %d gaps, audio %d packets (%d lost), in %lld ms, %zu B = "
                 "%lld kbit/s, %d sent, %s %d "
                 "at %lld ms; encode %lld ms, between frames %lld ms, send %lld ms, backlog max %zu B", c + 1,
                 v->frames, v->idrs, v->dropped, v->drops, v->audio, v->audio_lost, te - ts, v->bytes, te > ts ? (long long)v->bytes * 8 / (te - ts) : 0, v->sent,
                 ok ? "uploaded" : "upload failed", v->status, (long long)shot_since_ms(t0), v->enc_us / 1000, v->wait_us / 1000,
                 v->send_us / 1000, v->queued_max);
        step(what);
        if (ok)
            (*sent)++;
        else
            (*failed)++;
        pthread_mutex_destroy(&v->mu);
        pthread_cond_destroy(&v->cv);
    }
}

static void run_req(const struct req *r)
{
    struct timespec t0;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    char what[160];
    int sent = 0, failed = 0;
    snprintf(what, sizeof(what), "media: %s %s, %d pictures, %d cameras", r->kind, r->base, r->photos, r->cams);
    step(what);
    if (r->secs <= 0 || strcmp(r->kind, "video")) {
        logmsg("media: %s asked of the video image: not taken (the normal image's)", r->kind);
        failed = r->cams;
    } else {
        bool net = bridge_up();
        snprintf(what, sizeof(what), "media: Wi-Fi bridge %s", net ? "bound" : "not up");
        step(what);
        videos(r, net, &t0, &sent, &failed);
    }
    pthread_mutex_lock(&mu);
    snprintf(result, sizeof(result), "%d,%d,0", sent, failed);
    result_ready = true;
    pthread_mutex_unlock(&mu);
    snprintf(what, sizeof(what), "media: done, %d uploaded, %d failed, 0 skipped", sent, failed);
    step(what);
}

static void *video_thread(void *arg)
{
    (void)arg;
    /* the cameras and the microphone at the start, not at the SHOOT: the codec's first ~2 s are not sent (audio.h),
     * and the BL616's SHOOT follows the WAKE at once */
    int n = shot_open();
    if (n <= 0)
        logmsg("media: no camera answers at the start");
    /* said, so a console tells a start that never ends from a SHOOT that never came (tests/test147, 2026-12-21: the
     * image went silent after the microphone's first packet and neither could be told) */
    logmsg("media: %d cameras open, waiting for the SHOOT", n);
    for (;;) {
        pthread_mutex_lock(&mu);
        while (!asked_new)
            pthread_cond_wait(&cv, &mu);
        struct req r = asked;
        asked_new = false;
        pthread_mutex_unlock(&mu);
        run_req(&r);
    }
    return NULL;
}

void video_start(const char *ver)
{
    pthread_t t;
    version = ver;
    if (pthread_create(&t, NULL, video_thread, NULL) != 0)
        fatal("media: no thread");
}

void video_request(const char *arg)
{
    struct req r;
    memset(&r, 0, sizeof(r));
    bool ok = sscanf(arg, "%7[^,],%39[^,],%d,%d,%d,%d,%47[^,],%7s", r.kind, r.base, &r.cams, &r.photos, &r.gap_ms,
                     &r.secs, r.host, r.port) == 8 && r.cams >= 1 && r.cams <= JOB_CAMS && r.secs >= 0 && r.secs <= 600;
    logmsg("media: SHOOT taken: %s %s, %d s", ok ? r.kind : "?", ok ? r.base : "?", ok ? r.secs : 0);
    pthread_mutex_lock(&mu);
    if (!ok || asked_new) {             /* answered all the same: the BL616 waits for SENT */
        logmsg(ok ? "media: SHOOT dropped: one waits" : "media: SHOOT not understood: %s", arg);
        snprintf(result, sizeof(result), "0,%d,0", ok ? r.cams : 0);
        result_ready = true;
    } else {
        asked = r;
        asked_new = true;
        pthread_cond_broadcast(&cv);
    }
    pthread_mutex_unlock(&mu);
}

bool video_result(char *buf, size_t len)
{
    pthread_mutex_lock(&mu);
    bool got = result_ready;
    if (got)
        snprintf(buf, len, "%s", result);
    result_ready = false;
    pthread_mutex_unlock(&mu);
    return got;
}
