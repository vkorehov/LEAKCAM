/* The K230's console text kept for the server: klog.h */
#include "klog.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "FreeRTOS.h"
#include "task.h"
#include "bflb_mtimer.h"
#include "shell.h"

#include "api.h"
#include "device_id.h"

#define KLOG_CAP       12288u    /* a leak check with its video prints ~10 KB */
#define KLOG_PIECE     2048u     /* one request's text: one TLS record of the 4096 B the session takes */
#define KLOG_QUIET_MS  2000u

static char ring[KLOG_CAP];
static uint32_t head, sent;      /* bytes ever put / held by the server (or lost to the ring); the tasks' lock held */
static uint32_t put_ms;
static char piece[KLOG_PIECE + 1], path[API_PATH_CAP];
static uint32_t piece_at, piece_n;

void klog_put(const char *p, unsigned n)
{
    vTaskSuspendAll();
    for (unsigned i = 0; i < n; i++)
        ring[(head + i) % KLOG_CAP] = p[i] ? p[i] : ' ';   /* the piece goes out as a C string */
    head += n;
    if (head - sent > KLOG_CAP)
        sent = head - KLOG_CAP;  /* the oldest text is gone: the next piece's offset shows it */
    (void)xTaskResumeAll();
    put_ms = (uint32_t)bflb_mtimer_get_time_ms();
}

bool klog_pending(void)
{
    return head != sent;
}

bool klog_quiet(void)
{
    return (uint32_t)bflb_mtimer_get_time_ms() - put_ms >= KLOG_QUIET_MS;
}

bool klog_extra(struct wifi_check_target *x, int last)
{
    vTaskSuspendAll();
    if (last == 1 && piece_n && (int32_t)(piece_at + piece_n - sent) > 0)
        sent = piece_at + piece_n;                 /* the server holds it */
    piece_n = 0;
    if (x && head != sent) {
        piece_at = sent;
        piece_n = head - sent > KLOG_PIECE ? KLOG_PIECE : head - sent;
        for (uint32_t i = 0; i < piece_n; i++)
            piece[i] = ring[(piece_at + i) % KLOG_CAP];
        piece[piece_n] = 0;
    }
    (void)xTaskResumeAll();
    if (!x || !piece_n || last == 0)               /* a failed piece: the rest with the next check-in */
        return false;
    if (snprintf(path, sizeof(path), "/v1/devices/%s/klog?o=%lu", device_id(), (unsigned long)piece_at) >= (int)sizeof(path))
        vAssertCalled();                           /* API_PATH_CAP: a build-time mistake */
    *x = (struct wifi_check_target){ api_host(), api_port(), path, 200, NULL, 0, true, piece };
    return true;
}

/* `klog`: the state */
static void cmd_klog(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    printf("klog: %lu B of K230 console text taken, %lu B at the server or lost, %lu B waiting\r\n", (unsigned long)head,
           (unsigned long)sent, (unsigned long)(head - sent));
}
SHELL_CMD_EXPORT_ALIAS(cmd_klog, klog, the K230 console text kept for the server);
