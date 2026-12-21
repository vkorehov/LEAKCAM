/* The console without a cable: rcon.h */
#include "rcon.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "FreeRTOS.h"
#include "task.h"
#include "timers.h"
#include "shell.h"

#include "klog.h"
#include "usb_console2.h"

#define MS_DEFAULT   5000
#define MS_MAX       300000
#define LINE_MAX     110              /* under the shell's line (CONFIG_SHELL_CMD_SIZE 120) */
/* a window this short is waited out by the check-in that brought the order (the caller), so its text goes back on
 * that check-in's link at once: about window + 1 s for a command, not a check-in more (6-9 s, 2026-12-21). Longer
 * ones run beside the check-ins: the radio is free for what the command starts (a leak check, a capture) */
#define WAIT_MAX_MS  3000

static TimerHandle_t window;
static unsigned order;                /* the open window's order */
static bool open;

static void window_end(TimerHandle_t t)
{
    (void)t;
    if (!open)
        return;
    printf("console %u: end\r\n", order);
    open = false;
    klog_own_window(false);           /* what was kept goes to the server now */
}

/* "<key>":"<text>" inside [c, end): the text into out (cap bytes), false when absent or too long */
static bool text(const char *c, const char *end, const char *key, char *out, size_t cap)
{
    char k[12];
    snprintf(k, sizeof(k), "\"%s\":\"", key);
    const char *p = strstr(c, k);
    const char *q = p ? strchr(p + strlen(k), '"') : NULL;
    if (!p || !q || q > end || (size_t)(q - p - strlen(k)) >= cap)
        return false;
    memcpy(out, p + strlen(k), (size_t)(q - p) - strlen(k));
    out[(size_t)(q - p) - strlen(k)] = 0;
    return true;
}

static long number(const char *c, const char *end, const char *key)
{
    char k[12];
    snprintf(k, sizeof(k), "\"%s\":", key);
    const char *p = strstr(c, k);
    return p && p < end ? strtol(p + strlen(k), NULL, 10) : -1;
}

void rcon_answer(const char *body)
{
    const char *c = strstr(body, "\"console\":{");
    const char *end = c ? strchr(c, '}') : NULL;   /* the server sends no brace or quote inside a line */
    if (!end)
        return;
    static char line[LINE_MAX + 3];
    long n = number(c, end, "n"), ms = number(c, end, "ms");
    bool k230 = text(c, end, "k230", line, LINE_MAX + 1);
    bool cmd = !k230 && text(c, end, "cmd", line, LINE_MAX + 1);
    if (n < 0) {
        printf("console: order not understood, dropped\r\n");
        return;
    }
    if (open)
        window_end(window);           /* the order before it: its end said first */
    if (ms < 1)
        ms = MS_DEFAULT;
    if (ms > MS_MAX)
        ms = MS_MAX;
    if (!window)
        window = xTimerCreate("rcon", pdMS_TO_TICKS(1000), pdFALSE, NULL, window_end);
    if (!window)
        vAssertCalled();
    order = (unsigned)n;
    open = true;
    klog_own_window(true);
    printf("console %u: %s%s, kept %ld ms\r\n", order, k230 ? "to the K230: " : cmd ? "" : "listening",
           k230 || cmd ? line : "", ms);
    if (k230 || cmd) {
        size_t len = strlen(line);
        line[len++] = '\r';
        line[len++] = '\n';
        if (k230)
            usb_k230_rx((const uint8_t *)line, (uint32_t)len);   /* as typed on the K230's console port */
        else
            shell_exe_cmd((uint8_t *)line, (uint16_t)len);       /* as typed on this one: the shell's task runs it */
    }
    if (ms <= WAIT_MAX_MS) {
        vTaskDelay(pdMS_TO_TICKS((uint32_t)ms));
        window_end(window);
    } else if (xTimerChangePeriod(window, pdMS_TO_TICKS((uint32_t)ms), pdMS_TO_TICKS(100)) != pdPASS) {
        window_end(window);           /* no timer: closed at once, the lines so far still go */
    }
}

void rcon_init(void)
{
    usb_console_tee(klog_own);
}
