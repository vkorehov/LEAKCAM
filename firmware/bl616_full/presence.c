#include "presence.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "FreeRTOS.h"
#include "task.h"
#include "bflb_mtimer.h"
#include "easyflash.h"
#include "shell.h"

#include "api.h"
#include "climate.h"
#include "device_id.h"
#include "hbn_sleep.h"
#include "klog.h"
#include "rcon.h"
#include "capture.h"
#include "leak_check.h"
#include "metrics.h"
#include "ota_fetch.h"
#include "rtc_clock.h"
#include "switch_to_setup.h"
#include "thresholds.h"
#include "usb_power.h"
#include "wifi_check.h"

#define CHECKIN_S      3600                     /* until the server says otherwise (DESIGN.md 5.3.12: 60 min) */
#define CHECKIN_MIN_S  5
#define CHECKIN_MAX_S  3600
#define MISSED_MAX  3                        /* presence lost after this many failed check-ins in a row */
/* the held check-in on USB power (DESIGN.md 5.3.12 "Commands at once on USB power"): the check-in asks the server to
 * hold its answer up to the answer's own "hold" s, and the next one starts HELD_GAP_S after it, so what the server has
 * for the board arrives within seconds instead of at the next interval. On battery nothing changes */
#define HOLD_MAX_S     50
#define HELD_GAP_S     1
#define HOLD_LATE_S    10                    /* no answer this long after the hold's end: the check-in failed */
#define HELD_MIN_S     5                     /* held runs never start closer than this: a server that does not hold */

static uint32_t checkin_s = CHECKIN_S;
static enum wifi_check_state last = WIFI_CHK_IDLE;
static uint16_t last_detail;
static uint32_t last_ms;
static volatile bool busy;                   /* a check-in running or asked (presence_now): the sleep waits */
/* asked (presence_now) since the running check-in started: one more follows it. A request during a check-in used to be
 * dropped as "answered by it", also when it came after the server's answer (a `presence now` 1.4 s after the last
 * one: no check-in for 20 s, tests/test109 2026-11-10; the Wi-Fi change's "reported now" from inside a check-in) */
static volatile bool again;
static uint32_t hold_s;                      /* the server's longest hold, from its last answer; 0: none said yet */

/* a held answer is waited for while the board is on USB power and nobody else needs the radio: a leak check or a
 * capture (the K230's bridge), a check-in asked now */
static uint32_t hold_from;                   /* rtc s: the running held check-in's start */
static bool hold_late;                       /* its answer did not come in the hold + HOLD_LATE_S: a failed check-in */

static bool hold_waiting(void)
{
    /* a server that died or a connection cut without a reset never answers: without the limit the board waited for
     * good and never counted a missed check-in (the bench, 2026-12-20: the server locked up, the board held 3 min
     * until the server's restart closed the connection) */
    if (hold_from && rtc_clock_s() - hold_from > hold_s + HOLD_LATE_S) {
        hold_late = true;
        return false;
    }
    /* console text waits for the server (klog.h): a check-in of its own once it went quiet */
    if (klog_pending() && klog_quiet())
        return false;
    return usb_present() && !capture_busy() && !leak_check_busy() && !again;
}
static TaskHandle_t task;

static const char *answer;                   /* the running check-in's answer (check_in's buffer) */

/* after the answer, on its link (wifi_check.h extra): a console order of the bench first (rcon.h: a short one is
 * waited out here, so its text goes back on this same link), then the console text that waits (klog.h) */
static bool extra(struct wifi_check_target *x, int last)
{
    if (last < 0)
        rcon_answer(answer);
    return klog_extra(x, last);
}

static void no_progress(enum wifi_check_state st, uint16_t detail)
{
    (void)st;
    (void)detail;
}

/* a number in the server's JSON answer, "<key>":<n>; -1 when it is not there */
static long answer_value(const char *body, const char *key)
{
    char k[24];
    snprintf(k, sizeof(k), "\"%s\":", key);
    const char *p = strstr(body, k);
    return p ? strtol(p + strlen(k), NULL, 10) : -1;
}

/* a JSON string value "<key>":"..." at or after `from`, unescaped into out (\" \\ \/ and \u00XX; anything else
 * refused: an SSID is 1-32 bytes, a passphrase 8-63 printable); its length, -1 when absent or refused */
static int answer_string(const char *from, const char *key, char *out, size_t cap)
{
    char k[24];
    snprintf(k, sizeof(k), "\"%s\":\"", key);
    const char *p = strstr(from, k);
    if (!p)
        return -1;
    size_t n = 0;
    for (p += strlen(k); *p && *p != '"'; p++) {
        char c = *p;
        if (c == '\\') {
            c = *++p;
            if (c == 'u' && p[1] == '0' && p[2] == '0' && isxdigit((unsigned char)p[3]) && isxdigit((unsigned char)p[4])) {
                char hex[3] = { p[3], p[4], 0 };
                c = (char)strtol(hex, NULL, 16);
                p += 4;
            } else if (c != '"' && c != '\\' && c != '/')
                return -1;
        }
        if (n + 1 >= cap)
            return -1;
        out[n++] = c;
    }
    if (*p != '"')
        return -1;
    out[n] = 0;
    return (int)n;
}

/* a new network from the server (DESIGN.md 5.3.13): "wifi":{"ssid":..,"psk":..} in the answer, tested with the whole
 * check (join, address, internet, the API: a check-in on it), stored only when all pass, else the old one kept; the
 * result reported at once (`wchg`, the server notifies the phone of a failure). true when one was tried */
static bool wifi_change(const char *answer)
{
    const char *w = strstr(answer, "\"wifi\":{");
    if (!w)
        return false;
    char ssid[33], psk[64], path[API_PATH_CAP], body[256];
    int sl = answer_string(w, "ssid", ssid, sizeof(ssid));
    int pl = answer_string(w, "psk", psk, sizeof(psk));
    if (sl < 1 || pl < 0 || (pl > 0 && pl < 8)) {
        printf("presence: a Wi-Fi change the board cannot read\r\n");
        metrics_wifi_change(WIFI_CHK_JOIN_FAILED);
        return true;
    }
    printf("presence: trying the new Wi-Fi \"%s\" from the server\r\n", ssid);   /* the SSID is not secret */
    struct wifi_check_target t;
    api_poll_target(&t, path, ssid, (size_t)sl, body, sizeof(body));
    uint16_t detail;
    enum wifi_check_state st = wifi_check_run(ssid, (size_t)sl, psk, (size_t)pl, &t, NULL, no_progress, &detail);
    if (st == WIFI_CHK_INTERNET && (ef_set_env_blob("wifi_ssid", ssid, (size_t)sl) != EF_NO_ERR ||
                                ef_set_env_blob("wifi_psk", psk, (size_t)pl) != EF_NO_ERR))
        st = WIFI_CHK_SAVE_FAILED;
    if (st == WIFI_CHK_INTERNET) {
        (void)ef_del_env("wifi_ap");         /* the old network's access point: the next join scans for the new one */
        st = WIFI_CHK_SAVED;                     /* reported as the app's setup reports it: checked and stored */
    }
    memset(psk, 0, sizeof(psk));
    printf("presence: the new Wi-Fi: state 0x%02x detail %u, %s\r\n", st, detail,
           st == WIFI_CHK_SAVED ? "stored" : "the old one kept");
    metrics_wifi_change(st);
    presence_now();                          /* reported now, on the network it is on */
    return true;
}

static void check_in(void)
{
    char ssid[33], psk[64], path[API_PATH_CAP], body[768];   /* an upgrade offer ~280 B, a network, media IDs */
    size_t ss = 0, ps = 0;
    size_t sl = ef_get_env_blob("wifi_ssid", ssid, sizeof(ssid) - 1, &ss);
    size_t pl = ef_get_env_blob("wifi_psk", psk, sizeof(psk) - 1, &ps);
    if (ss == 0) {
        switch_to_setup(NULL);            /* erased (`provision erase`): a phone sets it there */
        return;
    }
    /* the network it is on, for the app (an SSID is not secret; the passphrase never leaves the board) */
    struct wifi_check_target t;
    api_poll_target(&t, path, ssid, sl, body, sizeof(body));
    body[0] = 0;
    answer = body;
    t.extra = extra;                         /* a console order and the console text after the answer, on the same link */
    if (hold_s > 0 && hold_waiting()) {      /* held: the server answers when it has something, or after hold_s */
        size_t at = strlen(path);
        if (snprintf(path + at, sizeof(path) - at, "&wait=%lu", (unsigned long)hold_s) >= (int)(sizeof(path) - at))
            vAssertCalled();                 /* API_PATH_CAP: a build-time mistake */
        t.waiting = hold_waiting;
        hold_from = rtc_clock_s();
        hold_late = false;
    }
    klog_checkin(true);                      /* this check-in's own lines ask for no check-in of their own */
    last = wifi_check_run(ssid, sl, psk, ps ? pl : 0, &t, NULL, no_progress, &last_detail);
    klog_checkin(false);
    hold_from = 0;
    if (hold_late && last == WIFI_CHK_INTERNET) {
        printf("presence: no answer %u s after the hold's end: a failed check-in\r\n", HOLD_LATE_S);
        last = WIFI_CHK_NO_INTERNET;
        last_detail = 0;
    }
    last_ms = (uint32_t)bflb_mtimer_get_time_ms();
    /* the server drives both intervals (DESIGN.md 5.3.12): "checkin", "leakcheck"; the clock comes with every answer's
     * X-Time header (wifi_check.c) */
    long v = last == WIFI_CHK_INTERNET ? answer_value(body, "checkin") : -1;
    if (v >= CHECKIN_MIN_S && v <= CHECKIN_MAX_S) {
        checkin_s = (uint32_t)v;
        metrics_intervals_set(checkin_s, 0);   /* kept across a reset */
    }
    if ((v = last == WIFI_CHK_INTERNET ? answer_value(body, "hold") : -1) >= 0)
        hold_s = v > HOLD_MAX_S ? HOLD_MAX_S : (uint32_t)v;
    if ((v = last == WIFI_CHK_INTERNET ? answer_value(body, "leakcheck") : -1) > 0)
        leak_check_every((uint32_t)v);
    /* the leak thresholds (thresholds.h): in flash when changed, the probe's comparator re-armed */
    if (last == WIFI_CHK_INTERNET && thresholds_set(answer_value(body, "probe_mv"), answer_value(body, "humid")))
        leak_check_probe();

    if (last == WIFI_CHK_CAPTIVE && last_detail == 410) {
        switch_to_setup("unused");        /* no user left: back to setup (DESIGN.md 5.3.5, tests/test111) */
        return;
    }
    if (last != WIFI_CHK_INTERNET) {
        /* presence does not flap: lost only after MISSED_MAX failed check-ins in a row, a short outage never starts
         * the setup firmware (DESIGN.md 5.3.6) */
        unsigned missed = hbn_sleep_missed() + 1;   /* in HBN RAM: through the sleep between check-ins */
        hbn_sleep_missed_set(missed);
        if (missed >= MISSED_MAX)
            switch_to_setup("lost");      /* presence lost, for whatever reason (tests/test117) */
        capture_answer("");               /* no answer: a K230 kept on for it goes off on battery */
        return;
    }
    hbn_sleep_missed_set(0);
    capture_answer(body);                 /* pictures / videos the server asks for (capture.c) */
    if (wifi_change(body))
        return;                           /* the rest of this answer waits for the next check-in, on its network */
    if (ota_fetch(body, ssid, sl, psk, ps ? pl : 0)) {
        switch_to_setup("ota");           /* the copy is in: the setup firmware unpacks it (DESIGN.md 5.3.7) */
        return;
    }
}

static void presence_task(void *arg)
{
    (void)arg;
    uint32_t kept, unused;
    metrics_intervals(&kept, &unused);
    if (kept >= CHECKIN_MIN_S && kept <= CHECKIN_MAX_S)
        checkin_s = kept;                    /* the server's, from before the reset */
    /* a reset: online within seconds of the start; a wake from HBN: the due one kept through the sleep */
    if (!hbn_sleep_woke())
        hbn_sleep_checkin_set(rtc_clock_s() + 5);
    for (;;) {
        int32_t left = (int32_t)(hbn_sleep_checkin_due() - rtc_clock_s());
        if (left > 0 && !again) {
            if (ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS((uint32_t)left * 1000)) == 0)
                continue;                  /* due now: looked at again */
        }
        again = false;                     /* every request so far: answered by this check-in */
        busy = true;
        /* a capture's upload has the radio (the K230's bridge): the check-in after its SENT. Both at once lost the
         * check-in's frames: 3-8 s handshakes and 2 of 7 check-ins failed (test143, 2026-11-12); 3 in a row would have
         * sent the board to the setup firmware. No limit of its own: capture.c's guard ends busy at the latest (120 s,
         * a focus session's secs + 60 s: a 10-min live session is not cut by the 60 s check-ins, DESIGN.md 5.3.17).
         * A leak check's upload and its wait for the server's judgement likewise: a check-in in the middle took the radio
         * and cut the K230's connection 7-14 s into its wait (2026-11-18, tests/test153: the server saw "context
         * canceled" at 15 s, the K230 DONE noserver); leak_check.c's JOB_MAX_MS ends busy at the latest */
        while (capture_busy() || leak_check_busy())
            vTaskDelay(pdMS_TO_TICKS(100));
        climate_read("check-in");          /* first, before the radio warms anything (DESIGN.md 5.3.15) */
        uint32_t began = rtc_clock_s();
        check_in();                        /* on USB and on battery; it needs a stored network */
        /* on USB power with a server that holds: the next one right after this one's answer (its hold is the wait) */
        bool next_held = last == WIFI_CHK_INTERNET && hold_s > 0 && usb_present();
        uint32_t due = rtc_clock_s() + (next_held ? HELD_GAP_S : checkin_s);
        /* console text that waits (klog.h) is the board's own reason, not a server that does not hold: no minimum */
        if (next_held && !klog_pending() && (int32_t)(began + HELD_MIN_S - due) > 0)
            due = began + HELD_MIN_S;
        hbn_sleep_checkin_set(due);
        busy = again;                      /* asked meanwhile: its own check-in next, no sleep before it */
        (void)ulTaskNotifyTake(pdTRUE, 0); /* the count only: `again` holds the request */
    }
}

bool presence_busy(void)
{
    return busy;
}

void presence_start(void)
{
    if (xTaskCreate(presence_task, "pres", 3072, NULL, 2, &task) != pdPASS)   /* the answer and a new network's check */
        vAssertCalled();
}

/* the check-in interval from a leak check's answer, through the K230's DONE (c=, DESIGN.md 5.3.30): taken at once, and
 * a shorter one moves the next check-in sooner (a leak just opened: every 15 s from now, not after the old interval) */
void presence_checkin(uint32_t s)
{
    if (s < CHECKIN_MIN_S || s > CHECKIN_MAX_S)
        return;
    if (s != checkin_s) {
        checkin_s = s;
        metrics_intervals_set(checkin_s, 0);   /* kept across a reset */
        printf("presence: check-in every %lu s (leak check answer)\r\n", (unsigned long)s);
    }
    uint32_t due = rtc_clock_s() + s;
    if ((int32_t)(hbn_sleep_checkin_due() - due) > 0) {
        hbn_sleep_checkin_set(due);
        if (task)
            xTaskNotifyGive(task);             /* the task waits on the old due: looked at again */
    }
}

void presence_now(void)
{
    if (task) {
        again = true;
        busy = true;                       /* asked: no sleep before it ran */
        xTaskNotifyGive(task);
    }
}

/* `presence`: the state; `presence now`: a check-in now (the bench: a new interval taken at once, not after the old) */
static void cmd_presence(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "now")) {
        presence_now();
        printf("presence: check-in now\r\n");
        return;
    }
    printf("presence: id %s, server %s:%s, check-in every %lu s\r\n", device_id(), api_host(), api_port(),
           (unsigned long)checkin_s);
    if (last_ms)
        printf("presence: last check-in state 0x%02x detail %u, %lu s ago, missed %u of %u\r\n", last, last_detail,
               (unsigned long)(((uint32_t)bflb_mtimer_get_time_ms() - last_ms) / 1000), hbn_sleep_missed(), MISSED_MAX);
    else
        printf("presence: no check-in yet\r\n");
}
SHELL_CMD_EXPORT_ALIAS(cmd_presence, presence, device ID and the last server check-in [now]);
