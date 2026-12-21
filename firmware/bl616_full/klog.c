/* Console text kept for the server: klog.h */
#include "klog.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "FreeRTOS.h"
#include "task.h"
#include "bflb_irq.h"
#include "bflb_mtimer.h"
#include "shell.h"

#include "api.h"
#include "device_id.h"

#define KLOG_CAP       12288u    /* a leak check with its video prints ~10 KB */
#define BLOG_CAP       4096u     /* the BL616's own lines in a console order's window: a command's answer, a check-in */
#define KLOG_PIECE     2048u     /* one request's text: one TLS record of the 4096 B the session takes */
#define KLOG_QUIET_MS  2000u     /* the K230's lines come in bursts: one check-in for a burst */
#define BLOG_QUIET_MS  500u      /* a shell command answers at once: its text on its way soon */

/* a log: bytes ever put / held by the server (or lost to the ring). The K230's is put by the session task (the
 * tasks' lock); the BL616's own from any context (interrupts off around its counters) */
struct klog {
    const char *name;                /* in the request's path */
    char *ring;
    uint32_t cap;
    volatile uint32_t head, sent;
};
static char kring[KLOG_CAP], bring[BLOG_CAP];
static struct klog logs[2] = { { "klog", kring, KLOG_CAP, 0, 0 }, { "blog", bring, BLOG_CAP, 0, 0 } };
static uint32_t put_ms, quiet_ms = KLOG_QUIET_MS;   /* the last text's time and how long it must be quiet */
static volatile bool urgent;         /* K230 text came that asks for a check-in of its own */
/* the BL616's own text up to here asks for one: what it printed outside a check-in, and all of it at a window's end.
 * A check-in's own lines (a join's ~2 KB, a line per request) lie past it and ride with the next check-in: counted as
 * asking, every check-in left more than it sent and the next one started at once, for the whole window (2026-12-21,
 * the bench: 7 check-ins with 8 requests each during one 45 s window) */
static volatile uint32_t own_mark;
static volatile bool own_open;       /* the BL616's own text is kept (klog_own_window) */
static volatile bool checking;       /* a check-in runs (klog_checkin) */
static volatile bool now;            /* a window closed: no waiting for quiet */
static char piece[KLOG_PIECE + 1], path[API_PATH_CAP];
static uint32_t piece_at, piece_n;
static struct klog *piece_of;

static void put(struct klog *l, const char *p, unsigned n)
{
    for (unsigned i = 0; i < n; i++)
        l->ring[(l->head + i) % l->cap] = p[i] ? p[i] : ' ';   /* the piece goes out as a C string */
    l->head += n;
    if (l->head - l->sent > l->cap)
        l->sent = l->head - l->cap;  /* the oldest text is gone: the next piece's offset shows it */
}

void klog_put(const char *p, unsigned n)
{
    vTaskSuspendAll();
    put(&logs[0], p, n);
    (void)xTaskResumeAll();
    put_ms = (uint32_t)bflb_mtimer_get_time_ms();
    quiet_ms = KLOG_QUIET_MS;
    urgent = true;
}

void klog_own(const char *p, unsigned n)
{
    if (!own_open)
        return;
    uintptr_t f = bflb_irq_save();
    put(&logs[1], p, n);
    if (!checking)
        own_mark = logs[1].head;
    bflb_irq_restore(f);
    if (!checking) {
        put_ms = (uint32_t)bflb_mtimer_get_time_ms();
        quiet_ms = BLOG_QUIET_MS;
    }
}

void klog_own_window(bool open)
{
    own_open = open;
    if (!open && logs[1].head != logs[1].sent) {
        own_mark = logs[1].head;
        now = true;
    }
}

void klog_checkin(bool running)
{
    checking = running;
}

bool klog_pending(void)
{
    return (urgent && logs[0].head != logs[0].sent) || (int32_t)(own_mark - logs[1].sent) > 0;
}

bool klog_quiet(void)
{
    return now || (uint32_t)bflb_mtimer_get_time_ms() - put_ms >= quiet_ms;
}

bool klog_extra(struct wifi_check_target *x, int last)
{
    uintptr_t f = bflb_irq_save();
    if (last == 1 && piece_n && (int32_t)(piece_at + piece_n - piece_of->sent) > 0)
        piece_of->sent = piece_at + piece_n;       /* the server holds it */
    if ((int32_t)(own_mark - logs[1].sent) <= 0)
        now = false;                               /* the closed window's text is there */
    bflb_irq_restore(f);
    piece_n = 0;
    if (!x || last == 0) {                         /* a failed piece: the rest with the next check-in */
        return false;
    }
    for (unsigned k = 0; k < 2 && !piece_n; k++) {
        struct klog *l = &logs[k];
        vTaskSuspendAll();
        uint32_t at = l->sent, n = l->head - at > KLOG_PIECE ? KLOG_PIECE : l->head - at;
        for (uint32_t i = 0; i < n; i++)
            piece[i] = l->ring[(at + i) % l->cap];
        piece[n] = 0;
        bool whole = l->head - at <= l->cap;       /* own text put meanwhile (an interrupt) may have run over it */
        (void)xTaskResumeAll();
        if (n && whole) {
            piece_of = l;
            piece_at = at;
            piece_n = n;
        }
    }
    if (!piece_n) {
        urgent = false;                            /* all of it is at the server */
        return false;
    }
    if (snprintf(path, sizeof(path), "/v1/devices/%s/%s?o=%lu", device_id(), piece_of->name, (unsigned long)piece_at) >=
        (int)sizeof(path))
        vAssertCalled();                           /* API_PATH_CAP: a build-time mistake */
    *x = (struct wifi_check_target){ api_host(), api_port(), path, 200, NULL, 0, true, piece };
    return true;
}

/* `klog`: the state */
static void cmd_klog(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    for (unsigned k = 0; k < 2; k++)
        printf("%s: %lu B of %s console text taken, %lu B at the server or lost, %lu B waiting\r\n", logs[k].name,
               (unsigned long)logs[k].head, k ? "the BL616's own" : "K230", (unsigned long)logs[k].sent,
               (unsigned long)(logs[k].head - logs[k].sent));
}
SHELL_CMD_EXPORT_ALIAS(cmd_klog, klog, the console text kept for the server);
