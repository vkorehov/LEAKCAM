#include "media.h"

#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "bridge.h"
#include "focus.h"
#include "http_post.h"
#include "jpeg_hw.h"
#include "job.h"
#include "leakcam.h"

#define QUALITY       85
#define MAX_PHOTOS    8                 /* the server's leak: 4 (2 per camera) */
#define CONNECT_S     20                /* the first upload: the BL616's join + the K230's DHCP (test100: <1 s each) */
#define TRIES         3                 /* an upload again after a failure: a check-in takes the radio a few s */

struct req {
    char kind[8], base[40], host[48], port[8];
    int cams, photos, gap_ms, secs;
};

struct photo {
    uint8_t *jpeg;
    size_t len;
    int n;                              /* p<n> */
    long long taken_ms;                 /* unix ms, 0: no clock */
};

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static struct req queue[2];
static unsigned q_n;
static bool result_ready;
static char result[32];

static long long ms_since(const struct timespec *t0)
{
    return shot_since_ms(t0);
}

struct shot {                           /* one request's pictures, filled by encode() per camera and round */
    const struct req *r;
    struct photo *ph;
    int n, failed, round;
    struct timespec taken;              /* the round's moment (job_shoot) */
};

/* a camera's frame, mapped in its video buffer (job_shoot -> cap_release_all): a JPEG of it, the moment in EXIF */
static void encode(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride, const void *frame,
                   void *ctx)
{
    struct shot *sh = ctx;
    int id = sh->round * sh->r->cams + (int)c->slot + 1;
    if ((int)c->slot >= sh->r->cams || id > sh->r->photos || sh->n >= MAX_PHOTOS)
        return;                                  /* a camera this request does not ask for */
    /* the moment: the job's, after the shot; no clock (the BL616 had none to give): no time in the picture, the
     * server keeps the upload's */
    struct timespec now;
    job_shot_time(&now);                         /* the shot's moment, the same for every camera of the round */
    time_t when = now.tv_sec > 1767225600 ? now.tv_sec : 0;   /* 2026-01-01 */
    struct photo *p = &sh->ph[sh->n];
    (void)y;
    (void)uv;
    (void)stride;
    p->len = jpeg_hw(frame, c->width, c->height, QUALITY, when, &p->jpeg);   /* the video encoder, no CPU */
    p->n = id;
    p->taken_ms = when ? (long long)now.tv_sec * 1000 + now.tv_nsec / 1000000 : 0;
    if (!p->len) {
        logmsg("media: p%d: JPEG failed", id);
        sh->failed++;
        return;
    }
    sh->n++;
}

static void run(const struct req *r)
{
    struct timespec t0;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    char what[160];
    if (!strcmp(r->kind, "ignore")) {   /* no picture: the cameras to ignore, in the <photos> field (5.3.18) */
        bool ok = job_ignore((unsigned)r->photos);
        pthread_mutex_lock(&mu);
        snprintf(result, sizeof(result), "%d,%d,0", ok, !ok);
        result_ready = true;
        pthread_mutex_unlock(&mu);
        return;
    }
    snprintf(what, sizeof(what), "media: %s %s, %d pictures, %d cameras", r->kind, r->base, r->photos, r->cams);
    step(what);
    /* a video is the video image's (video/video.c, DESIGN.md 5.3.14): the BL616 starts the K230 on it for one, a
     * leak's video after these pictures. Asked here (the boot stage did not take the BL616's wish): said, not taken */
    bool video = r->secs > 0 && !strcmp(r->kind, "video");
    bool focus = r->secs > 0 && !strcmp(r->kind, "focus");
    bool net = (r->photos > 0 || focus) && bridge_up();   /* first: the join and DHCP run while the pictures are taken */
    snprintf(what, sizeof(what), "media: Wi-Fi bridge %s", net ? "bound" : "not up");
    step(what);
    if (focus) {                        /* the app's focus adjustment (focus.c, DESIGN.md 5.3.17): its session, then SENT */
        char dev[16];
        snprintf(dev, sizeof(dev), "%.*s", (int)strcspn(r->base, "-"), r->base);
        unsigned frames = 0;
        int rc = net ? focus_run(r->host, r->port, dev, r->secs, &frames) : -1;
        pthread_mutex_lock(&mu);
        snprintf(result, sizeof(result), "%d,%d,0", rc == 0, rc != 0);
        result_ready = true;
        pthread_mutex_unlock(&mu);
        snprintf(what, sizeof(what), "media: focus session %s, %u frames", rc == 0 ? "done" : "failed", frames);
        step(what);
        return;
    }

    static struct photo ph[MAX_PHOTOS];
    struct shot sh = { .r = r, .ph = ph, .n = 0, .failed = 0 };
    int rounds = r->cams > 0 ? (r->photos + r->cams - 1) / r->cams : 0;
    for (int round = 0; round < rounds; round++) {
        if (round) {                                 /* the next round gap_ms after the first */
            long long wait = (long long)round * r->gap_ms - ms_since(&t0);
            if (wait > 0)
                usleep((useconds_t)(wait * 1000));
        }
        long long tc = ms_since(&t0);
        sh.round = round;
        int n0 = sh.n;
        int mask = job_shoot(encode, &sh, &sh.taken);   /* encode() per camera, the frame read in place */
        for (int c = 0; c < r->cams && c < JOB_CAMS; c++) {
            int id = round * r->cams + c + 1;
            if (id <= r->photos && !(mask & 1 << c)) {
                logmsg("media: p%d: camera %d gave no frame", id, c);
                sh.failed++;
            }
        }
        snprintf(what, sizeof(what), "media: round %d at %lld ms: cameras 0x%x, %d JPEGs (%zu + %zu B) at %lld ms",
                 round + 1, tc, mask, sh.n - n0, sh.n > n0 ? ph[n0].len : 0, sh.n > n0 + 1 ? ph[n0 + 1].len : 0,
                 ms_since(&t0));
        step(what);
    }
    int n = sh.n, failed = sh.failed;

    int sent = 0;
    for (int i = 0; i < n; i++) {
        char path[80], hdr[48];
        snprintf(path, sizeof(path), "/v1/media/%s-p%d", r->base, ph[i].n);
        if (ph[i].taken_ms)
            snprintf(hdr, sizeof(hdr), "X-Taken: %lld", ph[i].taken_ms);
        else
            hdr[0] = 0;
        int st = -1;
        for (int t = 0; net && t < TRIES && st != 200; t++) {
            if (t)
                sleep(1);
            st = http_post(r->host, r->port, path, "image/jpeg", hdr, ph[i].jpeg, ph[i].len, sent ? 5 : CONNECT_S);
        }
        snprintf(what, sizeof(what), "media: p%d %zu B: %s %d at %lld ms", ph[i].n, ph[i].len,
                 st == 200 ? "uploaded" : "upload failed", st, ms_since(&t0));
        step(what);
        if (st == 200)
            sent++;
        else
            failed++;
        free(ph[i].jpeg);
    }
    if (video) {
        logmsg("media: a video asked of the normal image: not taken (the video image's)");
        failed += r->cams;
    }
    int skipped = 0;
    pthread_mutex_lock(&mu);
    snprintf(result, sizeof(result), "%d,%d,%d", sent, failed, skipped);
    result_ready = true;
    pthread_mutex_unlock(&mu);
    snprintf(what, sizeof(what), "media: done, %d uploaded, %d failed, %d skipped", sent, failed, skipped);
    step(what);
}

static void *media_thread(void *arg)
{
    (void)arg;
    for (;;) {
        pthread_mutex_lock(&mu);
        while (!q_n)
            pthread_cond_wait(&cv, &mu);
        struct req r = queue[0];
        queue[0] = queue[1];
        q_n--;
        pthread_mutex_unlock(&mu);
        run(&r);
    }
    return NULL;
}

void media_start(void)
{
    pthread_t t;
    if (pthread_create(&t, NULL, media_thread, NULL) != 0)
        logmsg("media: thread not started");
}

void media_request(const char *arg)
{
    struct req r;
    memset(&r, 0, sizeof(r));
    if (sscanf(arg, "%7[^,],%39[^,],%d,%d,%d,%d,%47[^,],%7s", r.kind, r.base, &r.cams, &r.photos, &r.gap_ms, &r.secs,
               r.host, r.port) != 8 || r.cams < 1 || r.cams > JOB_CAMS || r.photos < 0 || r.photos > MAX_PHOTOS ||
        r.gap_ms < 0 || r.gap_ms > 60000) {
        logmsg("media: SHOOT not understood: %s", arg);
        pthread_mutex_lock(&mu);
        snprintf(result, sizeof(result), "0,0,0");   /* answered all the same: the BL616 waits for SENT */
        result_ready = true;
        pthread_mutex_unlock(&mu);
        return;
    }
    pthread_mutex_lock(&mu);
    if (q_n < 2)
        queue[q_n++] = r;
    else
        logmsg("media: SHOOT dropped: two waiting");
    pthread_cond_broadcast(&cv);
    pthread_mutex_unlock(&mu);
}

bool media_result(char *buf, size_t len)
{
    pthread_mutex_lock(&mu);
    bool got = result_ready;
    if (got)
        snprintf(buf, len, "%s", result);
    result_ready = false;
    pthread_mutex_unlock(&mu);
    return got;
}
