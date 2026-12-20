/* The K230 image's update over the air: see ota.h. The slot writer is the kernel's /dev/otaslot (ota_nand.h) */
#include "ota.h"

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "http_post.h"
#include "leakcam.h"
#include "ota_nand.h"

#define OTA_DEV   "/dev/otaslot"
#define OTA_PATH  "/v1/images/k230_rtt"
#define CONNECT_S 3                     /* the check's upload just used this server: it is there or it is not */

struct sink {
    int fd;                             /* /dev/otaslot, the other slot begun at the first piece */
    struct ota_begin slot;
    size_t done;
    int err;                            /* 0, else the step that failed */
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
    if (!s->done && ioctl(s->fd, OTA_IOC_BEGIN, &s->slot) != 0) {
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
