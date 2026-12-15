#include "leak_check.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "FreeRTOS.h"
#include "task.h"
#include "bflb_acomp.h"
#include "bflb_gpio.h"
#include "bflb_mtimer.h"
#include "bl616_common.h"   /* ENABLE */
#include "shell.h"

#include "api.h"
#include "board_pins.h"
#include "device_id.h"
#include "capture.h"
#include "hbn_sleep.h"
#include "k230_session.h"
#include "metrics.h"
#include "presence.h"
#include "rtc_clock.h"
#include "thresholds.h"
#include "usb_full.h"
#include "usb_power.h"
#include "wall_clock.h"

/* the reference is vio_sel x 50 mV, the scaling factor has no effect (tests/test034): the server's probe threshold,
 * 1100 mV by default (thresholds.h); dry the node sits at 1.65 V */
#define POLL_MS       100
#define WET_POLLS     2         /* wet this many polls in a row: a probe edge in a film of water chatters */
#define CHECK_S       86400     /* until the server says otherwise (DESIGN.md 5.3.12) */
#define CHECK_MIN_S   10        /* the bench's shortest (tests run at it: test108); a check takes a few s */
#define CHECK_MAX_S   (7 * 86400)
#define JOB_MAX_MS    75000     /* no DONE by then = the check failed (on battery also the K230 off) (per check: a
                                 * follow-up kept on starts it anew, DESIGN.md 5.3.30); capture + upload + the
                                 * K230's 45 s wait for the answer on the bench PC (user, 2026-11-18) */
#define KEEP_ON_S     60        /* a follow-up this soon: the K230 stays on and takes it itself (a boot costs more) */
#define SLOT_S        1800      /* an RTC check's slot: its time of day to the nearest 30 min (the server's "before") */

static volatile uint32_t check_s = CHECK_S;
static volatile bool busy;
static uint64_t busy_since;                /* core timer ms: within this boot (a check never spans a sleep) */
static unsigned checks, wet_edges;
static char last[48];                    /* "noserver,noserver,n=-1,c=-1" and room */
static int armed_mv;                       /* the comparator's reference as armed (`leak`, tests/test142) */
static char asked[12];                     /* the running check's reason: asked again after a K230 FATAL */
static bool retried;                       /* this check was asked again once */

bool leak_check_wet(void)
{
    return bflb_acomp_get_result(AON_ACOMP1_ID) == 0;   /* 1 while the probe node is above the reference */
}


static void probe_init(void)
{
    struct bflb_device_s *gpio = bflb_device_get_by_name("gpio");
    bflb_gpio_init(gpio, PIN_LEAK_SENS, GPIO_ANALOG | GPIO_FLOAT | GPIO_DRV_0);
    struct bflb_acomp_config_s cfg = {
        .mux_en = ENABLE,
        .pos_chan_sel = AON_ACOMP_CHAN_ADC0,                    /* GPIO20 */
        .neg_chan_sel = AON_ACOMP_CHAN_VIO_X_SCALING_FACTOR_1,
        .vio_sel = (uint8_t)(thresholds_probe_mv() / THR_PROBE_STEP),   /* a multiple of the step (thresholds.c) */
        .scaling_factor = AON_ACOMP_SCALING_FACTOR_1,
        .bias_prog = AON_ACOMP_BIAS_POWER_MODE1,                /* slowest, lowest current */
        .hysteresis_pos_volt = AON_ACOMP_HYSTERESIS_VOLT_30MV,
        .hysteresis_neg_volt = AON_ACOMP_HYSTERESIS_VOLT_30MV,
    };
    bflb_acomp_init(AON_ACOMP1_ID, &cfg);
    bflb_acomp_enable(AON_ACOMP1_ID);
    bflb_mtimer_delay_ms(1);                                    /* settling, slow bias */
    armed_mv = thresholds_probe_mv();
}

void leak_check_probe(void)
{
    probe_init();
    printf("leak: probe reference %d mV\r\n", thresholds_probe_mv());
}

/* a K230 leak check for `why`: a session with that reason, or CHECK to the K230 already on */
static void request(const char *why)
{
    busy = true;
    busy_since = bflb_mtimer_get_time_ms();
    if (why != asked) {                          /* a new check (not the retry below) */
        checks++;
        retried = false;
        snprintf(asked, sizeof(asked), "%s", why);
    }
    /* CHECK <why>,<device>,<host>,<port>,<slot>: where the K230 uploads the pictures (POST /v1/devices/<id>/check,
     * DESIGN.md 5.3.30); the slot (HHMM UTC) only for the RTC's checks, "-" for the probe's, humidity's, asked ones */
    char arg[72], slot[8] = "-";
    uint32_t now = wall_clock_now();
    if (!strcmp(why, "rtc") && now) {
        uint32_t day = (now + SLOT_S / 2) % 86400 / SLOT_S * SLOT_S;
        snprintf(slot, sizeof(slot), "%02lu%02lu", (unsigned long)(day / 3600), (unsigned long)(day % 3600 / 60));
    }
    snprintf(arg, sizeof(arg), "%s,%s,%s,%s,%s", why, device_id(), api_host(), API_MEDIA_PORT, slot);
    if (k230_session_active()) {
        printf("leak: check %s: CHECK to the running K230\r\n", arg);
    } else {
        printf("leak: check %s: K230 session\r\n", arg);
        k230_session_start(why, usb_full_cmd);   /* the cable's commands too, should a phone be plugged meanwhile */
    }
    k230_session_check(arg);                     /* sent once the K230 runs (after its WAKE) */
}

/* a DONE field "<key>=<n>": its value, or `none` without it */
static long field(const char *args, const char *key, long none)
{
    char k[8];
    snprintf(k, sizeof(k), ",%s=", key);
    const char *p = strstr(args, k);
    return p ? strtol(p + strlen(k), NULL, 10) : none;
}

/* DONE,<cam0>,<cam1>,n=<next s>,c=<checkin s> (DESIGN.md 5.3.30, 5.4): each camera's upload (sent / failed /
 * noserver) and the server's answer: the next pictures in n s (-1: none, the next slot), check-ins every c s (-1: the
 * BL616's own). Untagged fields are ignored (a K230 of the old format sent focus percentages there) */
void leak_check_done(const struct link_msg *m)
{
    snprintf(last, sizeof(last), "%s", m->args);
    long next = field(m->args, "n", -1), every = field(m->args, "c", -1);
    bool w = leak_check_wet();
    printf("leak: DONE %s %lu ms after the ask, probe %s\r\n", m->args,
           busy ? (unsigned long)(bflb_mtimer_get_time_ms() - busy_since) : 0UL, w ? "wet" : "dry");
    metrics_job(m->args);
    if (every > 0)
        presence_checkin((uint32_t)every);       /* at once: a leak just opened answers c=15 */
    if (next > KEEP_ON_S) {
        hbn_sleep_leak_set(rtc_clock_s() + (uint32_t)next);   /* the follow-up's RTC wake, kept in HBN RAM */
        printf("leak: follow-up in %ld s (RTC)\r\n", next);
    } else if (next > 0) {
        /* the K230 stays on and takes it itself; its DONE comes after it: the job's time cap starts anew then */
        busy_since = bflb_mtimer_get_time_ms() + (uint64_t)next * 1000;
        printf("leak: follow-up in %ld s, the K230 kept on\r\n", next);
        return;
    }
    busy = false;
    if (w)
        presence_now();                          /* the server sees the probe at once */
    /* on battery the K230 only for the check (DESIGN.md 5.3.12); kept on for pictures being taken and a wet probe's
     * check-in answer (its leak record: capture.c ends it otherwise) */
    if (!usb_present() && !capture_busy() && !w)
        k230_session_stop("leak check done");
}

bool leak_check_busy(void)
{
    return busy;
}

void leak_check_now(const char *why)
{
    if (busy)
        printf("leak: check %s: one running %lu ms already, its DONE answers it\r\n", why,
               (unsigned long)(bflb_mtimer_get_time_ms() - busy_since));
    else
        request(why);
}

void leak_check_every(uint32_t s)
{
    if (s < CHECK_MIN_S || s > CHECK_MAX_S || s == check_s)
        return;
    printf("leak: check every %lu s (server)\r\n", (unsigned long)s);
    check_s = s;
    metrics_intervals_set(0, s);             /* kept across a reset */
    hbn_sleep_leak_set(rtc_clock_s() + s);
}

static void watch_task(void *arg)
{
    (void)arg;
    unsigned wet_n = 0;
    /* a wake from HBN: the due check and the probe's state kept through the sleep (a probe gone wet meanwhile woke it:
     * its edge below). A reset: the check at the start on battery now; on USB the usb session's own first check (the
     * K230's job checks at its start) */
    bool was_wet = hbn_sleep_woke() ? hbn_sleep_wet() : leak_check_wet();
    if (!hbn_sleep_woke())
        hbn_sleep_leak_set(rtc_clock_s() + (usb_present() ? check_s : 0));
    hbn_sleep_wet_set(was_wet);
    for (;;) {
        uint32_t now = rtc_clock_s();
        bool w = leak_check_wet();
        wet_n = w ? wet_n + 1 : 0;
        if (!was_wet && wet_n >= WET_POLLS) {
            was_wet = true;
            hbn_sleep_wet_set(true);
            wet_edges++;
            printf("leak: probe wet\r\n");
            presence_now();                      /* the probe alone is reported at once (probe= in the check-in) */
            if (!busy)
                request("leak");
        } else if (was_wet && !w) {
            was_wet = false;
            hbn_sleep_wet_set(false);
            printf("leak: probe dry\r\n");
        }
        if ((int32_t)(now - hbn_sleep_leak_due()) >= 0) {
            hbn_sleep_leak_set(now + check_s);
            if (!busy)
                request("rtc");
        }
        /* the K230's program ended with a FATAL (a failed allocation or grab: it never reopens the cameras, DESIGN.md
         * 5.3.30) while the check ran: asked again once on a fresh K230 (user 2026-11-19, tests/test161); the crash
         * record keeps the FATAL line. A second failure: the check failed (the time cap below) */
        if (busy && !retried && !k230_session_active() && k230_session_fatal()) {
            retried = true;
            printf("leak: the K230 ended with a FATAL during the check: asked again on a fresh K230\r\n");
            request(asked);
        }
        /* no DONE in time: the check failed, on USB too (2026-11-18: the first check after a K230 NAND flash never got
         * its DONE and, on USB without this end, every later `leak check` answered "a check is running" for good);
         * only on battery the K230 goes off, on USB it stays on (DESIGN.md 5.3.11). Signed: a kept-on follow-up
         * starts in the future */
        if (busy && (int64_t)(bflb_mtimer_get_time_ms() - busy_since) > JOB_MAX_MS) {
            printf("leak: no DONE %u s after the ask: the check failed\r\n", JOB_MAX_MS / 1000);
            busy = false;
            if (!usb_present())
                k230_session_stop("leak check: no DONE");
        }
        vTaskDelay(pdMS_TO_TICKS(POLL_MS));
    }
}

void leak_check_start(void)
{
    uint32_t unused, kept;
    metrics_intervals(&unused, &kept);
    if (kept >= CHECK_MIN_S && kept <= CHECK_MAX_S)
        check_s = kept;                      /* the server's, from before the reset */
    probe_init();
    if (xTaskCreate(watch_task, "leak", 1024, NULL, 4, NULL) != pdPASS)
        vAssertCalled();
}

/* `leak`: the state; `leak check`: a check now (as the RTC's) */
static void cmd_leak(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "check")) {
        if (busy)
            printf("leak: a check is running\r\n");
        else
            request("rtc");
        return;
    }
    int32_t next = (int32_t)(hbn_sleep_leak_due() - rtc_clock_s());
    printf("leak: probe %s, every %lu s, next in %lu s, checks %u, wet edges %u, last %s%s, reference %d mV\r\n",
           leak_check_wet() ? "wet" : "dry", (unsigned long)check_s, (unsigned long)(next > 0 ? next : 0), checks,
           wet_edges, last[0] ? last : "none", busy ? ", one running" : "", armed_mv);
}
SHELL_CMD_EXPORT_ALIAS(cmd_leak, leak, leak checks: probe and last result [check]);
