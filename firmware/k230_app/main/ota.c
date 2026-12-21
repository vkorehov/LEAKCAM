/* The K230 image's update over the air: see ota.h. The slot writer is the kernel's /dev/otaslot (ota_nand.h) */
#include "ota.h"

#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "http_post.h"
#include "leakcam.h"
#include "ota_nand.h"
#include "ota_sha256.h"

#define OTA_DEV   "/dev/otaslot"
#define OTA_PATH  "/v1/images/k230_rtt"

/* a part with one image of its own, kept the same as the server's: the video image's slot, the SPL */
struct part {
    const char *what, *path;
    int sum, begin, commit;             /* its ioctls */
    size_t whole;                       /* > 0: taken whole into memory first (at most this), checked, then written */
};
static const struct part VIDEO = { "the video image", "/v1/images/k230_video", OTA_IOC_VIDEO_SUM, OTA_IOC_VIDEO_BEGIN,
                                   OTA_IOC_VIDEO_COMMIT, 0 };
/* the SPL: between its begin and a commit that passes the board has no first copy to boot, so its place is touched
 * only with the whole image in memory and its own sum right, and a failed write is written again at once from there
 * (ota_nand.h) */
#define SPL_TRIES 3
static const struct part SPL = { "the SPL", "/v1/images/k230_spl", OTA_IOC_SPL_SUM, OTA_IOC_SPL_BEGIN,
                                 OTA_IOC_SPL_COMMIT, 512 * 1024 };
#define K230_HDR_LEN 0x210              /* the K230 firmware header before an image's payload (ota_nand.c HDR_LEN) */
#define CONNECT_S 3                     /* the check's upload just used this server: it is there or it is not */

struct sink {
    int fd;                             /* /dev/otaslot, the other slot begun at the first piece */
    const struct part *part;            /* a part of its own, not the other A/B slot */
    struct ota_begin slot;
    size_t done;
    int err;                            /* 0, else the step that failed */
    uint8_t *mem;                       /* a part taken whole: the image so far */
};

static long ms_now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* a piece of the image into the other slot; the slot is begun (its first block erased) only once the server really
 * sends an image, so a 304 touches nothing */
static int piece(const void *p, size_t n, void *ctx)
{
    struct sink *s = ctx;
    if (s->part && s->part->whole) {    /* into memory: its place is not touched before the image is whole */
        if (!s->mem && !(s->mem = malloc(s->part->whole))) {
            s->err = 3;
            return -1;
        }
        if (s->done + n > s->part->whole) {
            s->err = 4;
            return -1;
        }
        memcpy(s->mem + s->done, p, n);
        s->done += n;
        return 0;
    }
    if (!s->done && (s->part ? ioctl(s->fd, s->part->begin, NULL) : ioctl(s->fd, OTA_IOC_BEGIN, &s->slot)) != 0) {
        s->err = 1;
        return -1;
    }
    if (write(s->fd, p, n) != (ssize_t)n) {
        s->err = 2;
        return -1;
    }
    s->done += n;
    return 0;
}

int ota_update(const char *host, const char *port)
{
    struct ota_running run;
    char tag[96] = "If-None-Match: \"";
    struct sink s = { .fd = open(OTA_DEV, O_RDWR) };
    if (s.fd < 0) {
        logmsg("ota: open " OTA_DEV ": %s", strerror(errno));
        return -1;
    }
    if (ioctl(s.fd, OTA_IOC_RUNNING, &run) != 0) {
        logmsg("ota: the running slot's header not read");
        close(s.fd);
        return -1;
    }
    size_t at = strlen(tag);
    for (unsigned i = 0; i < sizeof(run.sum); i++)
        at += (size_t)snprintf(tag + at, sizeof(tag) - at, "%02x", run.sum[i]);
    snprintf(tag + at, sizeof(tag) - at, "\"");
    if (run.boots != run.slot) {        /* an update written in an earlier check and not booted yet (the restart was
                                           not taken): the power cycle first, the next session asks the server again */
        logmsg("ota: slot %c runs, slot %c boots next: a restart is due", run.slot, run.boots);
        close(s.fd);
        return 1;
    }
    long t0 = ms_now();
    size_t len = 0;
    int st = http_get_stream(host, port, OTA_PATH, tag, piece, &s, &len, CONNECT_S);
    long t1 = ms_now();
    if (st == 304) {
        logmsg("ota: the image is current (%.8s..., asked in %ld ms)", tag + 16, t1 - t0);
        close(s.fd);
        return 0;
    }
    if (st != 200 || s.err) {
        /* a slot begun and not committed keeps its old record or none: the running slot boots on */
        logmsg("ota: FAILED: status %d, %zu of %zu B, %s: the running image stays", st, s.done, len,
               s.err == 1 ? "the other slot not begun" : s.err == 2 ? "a write into the slot failed" : "the download");
        close(s.fd);
        return -1;
    }
    uint32_t version = s.slot.version;
    int rc = ioctl(s.fd, OTA_IOC_COMMIT, &version);
    long t2 = ms_now();
    close(s.fd);
    if (rc != 0) {
        logmsg("ota: FAILED: %zu B into slot %c in %ld ms, its check or record failed: the running image stays",
               s.done, s.slot.slot, t1 - t0);
        return -1;
    }
    logmsg("ota: %zu B into slot %c in %ld ms (%ld kB/s), read back and record %u in %ld ms: slot %c boots next",
           s.done, s.slot.slot, t1 - t0, t1 > t0 ? (long)(s.done / 1024) * 1000 / (t1 - t0) : 0, (unsigned)version,
           t2 - t1, s.slot.slot);
    return 1;
}

/* an image in memory against its own K230 header: the length it names and the SHA-256 of what follows the header */
static bool image_ok(const uint8_t *m, size_t n)
{
    uint32_t len = 0;
    uint8_t sum[32];
    struct ota_sha256 h;
    if (n < K230_HDR_LEN || memcmp(m, "K230", 4) != 0)
        return false;
    memcpy(&len, m + 4, 4);
    if (n != K230_HDR_LEN + (size_t)len)
        return false;
    ota_sha256_init(&h);
    ota_sha256_update(&h, m + K230_HDR_LEN, len);
    ota_sha256_final(&h, sum);
    return memcmp(sum, m + 12, sizeof(sum)) == 0;
}

/* a part kept the same as the server's: 0 current (or the server has none), 1 written and checked, -1 failed */
static int part_update(const struct part *p, const char *host, const char *port)
{
    uint8_t sum[32];
    char tag[96] = "";
    struct sink s = { .fd = open(OTA_DEV, O_RDWR), .part = p };
    if (s.fd < 0) {
        logmsg("ota: open " OTA_DEV ": %s", strerror(errno));
        return -1;
    }
    long t0 = ms_now();
    bool have = ioctl(s.fd, p->sum, sum) == 0;   /* the part read whole: ~12 MB/s (tests/test017) */
    if (have) {
        size_t at = (size_t)snprintf(tag, sizeof(tag), "If-None-Match: \"");
        for (unsigned i = 0; i < sizeof(sum); i++)
            at += (size_t)snprintf(tag + at, sizeof(tag) - at, "%02x", sum[i]);
        snprintf(tag + at, sizeof(tag) - at, "\"");
    }
    long t1 = ms_now();
    size_t len = 0;
    int st = http_get_stream(host, port, p->path, tag, piece, &s, &len, CONNECT_S);
    long t2 = ms_now();
    int rc = -1;
    if (st == 304 || (st == 404 && !s.done)) {
        if (st == 304)
            logmsg("ota: %s is current (%.8s..., read in %ld ms, asked in %ld ms)", p->what, tag + 16, t1 - t0, t2 - t1);
        rc = 0;                         /* 404: the server has none to give */
    } else if (st != 200 || s.err) {
        /* a part begun and not finished holds no whole image: the next look finds that and asks again */
        static const char *const why[] = { "the download", "not begun", "a write failed", "no memory", "too long" };
        logmsg("ota: %s FAILED: status %d, %zu of %zu B, %s; its place %s", p->what, st, s.done, len, why[s.err],
               p->whole ? "not touched" : s.done ? "holds no image now" : have ? "keeps its image" : "holds none");
        if (!p->whole && s.done && ioctl(s.fd, p->commit, NULL) == 0)
            logmsg("ota: %s: a cut write passed its check", p->what);   /* cannot be: its length is in its header */
    } else if (p->whole && !image_ok(s.mem, s.done)) {
        logmsg("ota: %s FAILED: the %zu B from the server are no whole image: its place not touched", p->what, s.done);
    } else if (p->whole) {
        for (int i = 1; i <= SPL_TRIES && rc != 1; i++) {
            bool put = ioctl(s.fd, p->begin, NULL) == 0 && write(s.fd, s.mem, s.done) == (ssize_t)s.done;
            if (put && ioctl(s.fd, p->commit, NULL) == 0)
                rc = 1;
            else
                logmsg("ota: %s: write %d of %d FAILED (%s)", p->what, i, SPL_TRIES, put ? "its check" : "the write");
        }
        if (rc == 1)
            logmsg("ota: %s: %zu B taken in %ld ms, written and read back in %ld ms (%s before)", p->what, s.done,
                   t2 - t1, ms_now() - t2, have ? "another image" : "no image");
        else
            logmsg("ota: %s NOT WRITTEN after %d tries: no K230 power-off before it is", p->what, SPL_TRIES);
    } else if (ioctl(s.fd, p->commit, NULL) != 0) {
        logmsg("ota: %s FAILED: %zu B written in %ld ms, its check failed: its place holds no image", p->what, s.done,
               t2 - t1);
    } else {
        logmsg("ota: %s: %zu B written in %ld ms (%ld kB/s), read back and checked in %ld ms (%s before)", p->what,
               s.done, t2 - t1, t2 > t1 ? (long)(s.done / 1024) * 1000 / (t2 - t1) : 0, ms_now() - t2,
               have ? "another image" : "no image");
        rc = 1;
    }
    free(s.mem);
    close(s.fd);
    return rc;
}

int ota_video_update(const char *host, const char *port)
{
    return part_update(&VIDEO, host, port);
}

int ota_spl_update(const char *host, const char *port)
{
    return part_update(&SPL, host, port);
}
