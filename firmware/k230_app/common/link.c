/* The program's side of the BL616: see link.h. */
#define _GNU_SOURCE
#include "link.h"

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "leakcam.h"
#include "sys_stat.h"

#define HEARTBEAT_HALF_PERIOD_MS 500
#define READY_RETRY_MS           1000
#define READY_TRIES              3       /* the BL616 is up before it powers us: no answer in ~5 s = fail fast, power off (battery) */
#define ALIVE_PIN                2           /* K230 IO2 */
/* the battery (tests/test023): 12-bit ADC on VBAT/3, 1.8 V reference: 5400 mV full scale nominal, 5329 mV calibrated
 * against a meter on C15 (4.07-4.37 V); a mean of 64 conversions (one: sd 52 mV, 64: ~6 mV) */
#define BAT_ADC_CHANNEL          1
#define BAT_FULL_SCALE_MV        5329u
#define BAT_SAMPLES              64u
#define ADC_IOCTL_ENABLE         0
#define STATUS_PERIOD_MS         60000   /* STATUS with a fresh battery reading (k230_link.h): a long session stays current */

static int link_fd = -1, gpio_fd = -1;
static int bat_mv = -1;                 /* the battery read at the start, -1 = the ADC failed */
static volatile sig_atomic_t heartbeat_run = 1;
static pthread_t hb;
static const char *version = "";        /* the build that runs, for STATUS (link_up) */

void logmsg(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    fprintf(stderr, "leakcam: ");
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    va_end(ap);
}

static uint64_t now_ms(void);

/* fail fast (product application standard): one line naming it, then the program ends; the heartbeat stops with it
 * and the BL616 cuts the power (its crash record keeps the line: k230_session.c). Also a failed grab (main/job.c, video/video.c; DESIGN.md
 * 5.3.30: a fresh K230 instead of reopening the cameras). The K230 crash recorder (DESIGN.md 5.3.3) is to come */
void fatal(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    fprintf(stderr, "leakcam: FATAL: ");
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    va_end(ap);
    exit(1);
}

static char *brk0;                      /* the program break at the start */

void step(const char *what)
{
    char *b = sbrk(0);
    if (!brk0)
        brk0 = b;
    logmsg("%s: t %llu ms, heap +%ld B", what, (unsigned long long)now_ms(), (long)(b - brk0));
}

/* the kernel's free memory (RT-Smart's pages: the video encoder's working pages come from them, not from the media
 * memory; the second encoder found none on 2026-12-20, tests/test164 HISTORY) */
void mem_note(const char *what)
{
    /* /dev/sysstat (our kernel driver, sys_stat.h): the page allocator the video encoder takes its working pages
     * from, ~12 MB a native channel (tests/test147, test148), and the kernel heap */
    struct sys_stat m = { 0 };
    int fd = open("/dev/sysstat", O_RDONLY);
    bool ok = fd >= 0 && read(fd, &m, sizeof(m)) == (ssize_t)sizeof(m);
    if (fd >= 0)
        close(fd);
    if (!ok)
        logmsg("%s: memory: not read (%s)", what, strerror(errno));
    else
        logmsg("%s: memory: pages free %u of %u kB, kernel heap free %u (lowest %u) of %u kB", what,
               (unsigned)(m.page_free / 1024), (unsigned)(m.page_total / 1024), (unsigned)(m.heap_free / 1024),
               (unsigned)(m.heap_min_free / 1024), (unsigned)(m.heap_total / 1024));
}

static uint64_t now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000u + ts.tv_nsec / 1000000u;
}

/* ---------------- heartbeat ---------------- */

/* the RT-Smart GPIO device: one ioctl sets a pin's mode, then the file offset is the pin and one byte written is its
 * level (kernel ABI of bsp/maix3 drv_gpio, 'G' 0 = set mode, 0 = output) */
struct gpio_cfg {
    uint16_t pin;
    uint16_t value;
};
#define GPIO_IOCTL_SET_MODE _IOW('G', 0, struct gpio_cfg *)

static void alive_set(int v)
{
    uint8_t b = (uint8_t)v;
    if (lseek(gpio_fd, ALIVE_PIN, SEEK_SET) != ALIVE_PIN || write(gpio_fd, &b, 1) != 1)
        fatal("heartbeat: set GPIO%d: %s", ALIVE_PIN, strerror(errno));
}

static int alive_open(void)
{
    struct gpio_cfg c = { .pin = ALIVE_PIN, .value = 0 };
    gpio_fd = open("/dev/gpio", O_RDWR);
    if (gpio_fd < 0 || ioctl(gpio_fd, GPIO_IOCTL_SET_MODE, &c) != 0) {
        logmsg("GPIO%d as output: %s", ALIVE_PIN, strerror(errno));
        return -1;
    }
    alive_set(0);
    return 0;
}

static void *heartbeat_thread(void *arg)
{
    (void)arg;
    int v = 0;
    struct timespec half = { 0, HEARTBEAT_HALF_PERIOD_MS * 1000000L };
    while (heartbeat_run) {
        v ^= 1;
        alive_set(v);
        nanosleep(&half, NULL);
    }
    return NULL;
}

/* ---------------- link: $<seq>,<CMD>[,args]*XX, every command answered ---------------- */

#define LINK_INBOX 4

static unsigned tx_next;                /* our next seq, 0..255 */
static int rx_last = -1;                /* last seq accepted from the BL616 */
static struct link_frame inbox[LINK_INBOX];  /* commands that arrived while we waited for an answer */
static unsigned in_head, in_count;

static int battery_read_mv(void)
{
    uint32_t raw, sum = 0;
    int fd = open("/dev/adc", O_RDWR);
    bool ok = fd >= 0 && ioctl(fd, ADC_IOCTL_ENABLE, BAT_ADC_CHANNEL) == 0;
    for (unsigned i = 0; ok && i < BAT_SAMPLES; i++) {
        ok = lseek(fd, BAT_ADC_CHANNEL, SEEK_SET) == BAT_ADC_CHANNEL &&
             read(fd, &raw, sizeof(raw)) == (ssize_t)sizeof(raw) && raw <= 4095;
        sum += raw;
    }
    if (fd >= 0)
        close(fd);
    if (!ok) {
        logmsg("battery: ADC channel %d: %s", BAT_ADC_CHANNEL, strerror(errno));
        return -1;
    }
    return (int)(((uint64_t)sum * BAT_FULL_SCALE_MV + 4095u * BAT_SAMPLES / 2) / (4095u * BAT_SAMPLES));
}

/* every frame carries the battery as its attribute (k230_link.h), ACKs too */
static void send_frame(unsigned seq, const char *cmd, const char *arg)
{
    char body[LINK_MAX_LINE], frame[LINK_MAX_LINE + 8];
    if (arg && *arg)
        snprintf(body, sizeof(body), "%u,%s,%s;b=%d", seq, cmd, arg, bat_mv);
    else
        snprintf(body, sizeof(body), "%u,%s;b=%d", seq, cmd, bat_mv);
    int n = snprintf(frame, sizeof(frame), "$%s*%02X\n", body, link_crc8(body, body + strlen(body)));
    if (write(link_fd, frame, n) != n)
        fatal("link write: %s", strerror(errno));
}

/* frames longer than the caller's buffer are rejected, never truncated into a valid-looking command */
static bool copy_field(char *dst, size_t dstlen, const char *src)
{
    size_t n = strlen(src);
    if (n >= dstlen)
        return false;
    memcpy(dst, src, n + 1);
    return true;
}

/* the BL616's wall clock on its frames (;t=, k230_link.h; DESIGN.md 5.3.12): the K230's clock set from it only when
 * it is more than 5 s off (user, 2026-11-07; after a boot always: the clock starts at 0) */
static void take_time(long t)
{
    struct timespec now;
    clock_gettime(CLOCK_REALTIME, &now);
    long off = (long)now.tv_sec - t;
    if (off >= -5 && off <= 5)
        return;
    struct timespec ts = { .tv_sec = t, .tv_nsec = 0 };
    if (clock_settime(CLOCK_REALTIME, &ts) != 0)
        logmsg("clock: not set: %s", strerror(errno));
    else
        logmsg("clock: %ld from the BL616 (was %+ld s off)", t, off);
}

/* true with f filled when a valid frame arrives within timeout_ms (0: what is buffered only) */
static bool read_frame(struct link_frame *f, int timeout_ms)
{
    static char line[LINK_MAX_LINE + 16];   /* + the BL616's ;t=<unix s> */
    static size_t len;
    static bool in_frame;
    uint64_t end = now_ms() + (uint64_t)timeout_ms;

    for (;;) {
        int left = (int)(end - now_ms());
        struct pollfd p = { .fd = link_fd, .events = POLLIN };
        int rc = poll(&p, 1, left < 0 ? 0 : left);
        if (rc < 0 && errno == EINTR)
            continue;
        if (rc <= 0)
            return false;
        char c;
        while (read(link_fd, &c, 1) == 1) {
            if (c == '$') { in_frame = true; len = 0; continue; }
            if (!in_frame || c == '\r') continue;
            if (c != '\n') {
                if (len < sizeof(line) - 1) line[len++] = c; else in_frame = false;
                continue;
            }
            in_frame = false;
            line[len] = 0;
            char *star = strchr(line, '*');
            if (!star || strtoul(star + 1, NULL, 16) != link_crc8(line, star))
                continue;
            *star = 0;
            char *attr = strrchr(line, ';');
            if (attr && attr[1] == 't' && attr[2] == '=') {
                *attr = 0;
                take_time(strtol(attr + 3, NULL, 10));
            }
            char *end_seq;
            unsigned long seq = strtoul(line, &end_seq, 10);
            if (end_seq == line || *end_seq != ',' || seq > 255)
                continue;
            char *cmd = end_seq + 1, *comma = strchr(cmd, ',');
            if (comma)
                *comma = 0;
            if (*cmd && copy_field(f->cmd, sizeof(f->cmd), cmd) &&
                copy_field(f->arg, sizeof(f->arg), comma ? comma + 1 : "")) {
                f->seq = (unsigned)seq;
                return true;
            }
        }
    }
}

/* a command from the BL616: answered ACK; a repeat (our ACK was lost) is answered again, not delivered twice */
static bool accept_cmd(const struct link_frame *f)
{
    char s[8];
    snprintf(s, sizeof(s), "%u", f->seq);
    send_frame(f->seq, "ACK", s);
    if ((int)f->seq == rx_last)
        return false;
    rx_last = (int)f->seq;
    return true;
}

static void inbox_put(const struct link_frame *f)
{
    if (in_count == LINK_INBOX)
        fatal("link: inbox full at %s (the BL616 sends one command at a time)", f->cmd);
    inbox[(in_head + in_count++) % LINK_INBOX] = *f;
}

/* send a command and wait for its answer, resending; BL616 commands arriving meanwhile wait in the inbox */
enum link_end link_cmd(const char *cmd, const char *arg)
{
    unsigned seq = tx_next;
    tx_next = (tx_next + 1) & 255;
    for (int t = 0; t < LINK_TRIES; t++) {
        send_frame(seq, cmd, arg);
        uint64_t end = now_ms() + LINK_ACK_TIMEOUT_MS;
        struct link_frame f;
        while (now_ms() < end) {
            if (!read_frame(&f, (int)(end - now_ms())))
                continue;
            unsigned long s = strtoul(f.arg, NULL, 10);
            if (!strcmp(f.cmd, "ACK") && s == seq)
                return LINK_ACKED;
            if (!strcmp(f.cmd, "NAK") && s == seq)
                return LINK_NAKED;
            if (strcmp(f.cmd, "ACK") && strcmp(f.cmd, "NAK") && accept_cmd(&f))
                inbox_put(&f);
        }
    }
    return LINK_TIMED_OUT;
}

/* the next command from the BL616 (the inbox first), within timeout_ms */
bool link_next(struct link_frame *f, int timeout_ms)
{
    if (in_count) {
        *f = inbox[in_head];
        in_head = (in_head + 1) % LINK_INBOX;
        in_count--;
        return true;
    }
    uint64_t end = now_ms() + (uint64_t)timeout_ms;
    do {
        if (read_frame(f, (int)(end - now_ms())) && strcmp(f->cmd, "ACK") && strcmp(f->cmd, "NAK") && accept_cmd(f))
            return true;
    } while (now_ms() < end);
    return false;
}

/* the die temperature in tenths of C (the TS driver, /dev/ts: one double per read), -1000 = no reading */
static int die_x10(void)
{
    double t;
    int fd = open("/dev/ts", O_RDONLY);
    bool ok = fd >= 0 && read(fd, &t, sizeof(t)) == (ssize_t)sizeof(t);
    if (fd >= 0)
        close(fd);
    return ok && t > -60 && t < 200 ? (int)(t * 10) : -1000;
}

/* every STATUS_PERIOD_MS, or asked now: the battery read again and STATUS,<uptime s>,<version>,<die x10>,<heap free>,
 * <heap min free>,<pages free B> sent (it carries the reading as every frame does); the BL616 keeps it all for its
 * check-in (DESIGN.md 5.3.9, 5.3.10) */
void link_status(bool now_asked)
{
    static uint64_t last;
    uint64_t now = now_ms();
    if (!now_asked && last && now - last < STATUS_PERIOD_MS)
        return;
    last = now;
    bat_mv = battery_read_mv();
    struct sys_stat m = { 0 };
    int fd = open("/dev/sysstat", O_RDONLY);
    if (fd < 0 || read(fd, &m, sizeof(m)) != (ssize_t)sizeof(m))
        logmsg("sysstat: %s", strerror(errno));   /* zeros: no reading */
    if (fd >= 0)
        close(fd);
    char arg[128];
    snprintf(arg, sizeof(arg), "%llu,%s,%d,%llu,%llu,%llu", (unsigned long long)(now / 1000), version, die_x10(), (unsigned long long)m.heap_free, (unsigned long long)m.heap_min_free,
             (unsigned long long)m.page_free);
    if (link_cmd("STATUS", arg) != LINK_ACKED)
        logmsg("STATUS not answered");
}

uint64_t link_now_ms(void)
{
    return now_ms();
}

int link_poll_fd(void)
{
    return link_fd;
}

void link_up(const char *ver, struct link_frame *wake)
{
    version = ver;
    link_fd = open("/dev/link", O_RDWR | O_NONBLOCK);
    if (link_fd < 0 || alive_open() != 0) {
        fatal("no link or GPIO: %s", strerror(errno));
    }
    if (pthread_create(&hb, NULL, heartbeat_thread, NULL) != 0)
        fatal("heartbeat: no thread");
    step("start");
    logmsg("version %s", version);      /* the build that runs (tests/test130 step 12: the new slot's) */
    mem_note("start");
    bat_mv = battery_read_mv();
    char bat[32];
    snprintf(bat, sizeof(bat), "battery %d mV", bat_mv);
    step(bat);

    bool woken = false;
    for (int t = 0; t < READY_TRIES && !woken; t++) {
        if (link_cmd("READY", NULL) != LINK_ACKED) {
            logmsg("READY not answered");
            continue;
        }
        woken = link_next(wake, READY_RETRY_MS * 3) && !strcmp(wake->cmd, "WAKE");
    }
    if (!woken) {
        fatal("no WAKE from the BL616");
    }
    char what[48];
    snprintf(what, sizeof(what), "WAKE %.*s", (int)strcspn(wake->arg, ","), wake->arg);
    step(what);
}

void link_down(void)
{
    heartbeat_run = 0;                  /* the BL616 cuts the power 2 s after the last edge */
    pthread_join(hb, NULL);
}
