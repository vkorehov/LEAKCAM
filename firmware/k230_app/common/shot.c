/* A lit shot of both cameras, the shared part: see shot.h. Its log lines keep the "job:" they had in the leak check's
 * file (the test runners and the server's reader of the console know them by it). */
#include "shot.h"

#include <fcntl.h>
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "audio.h"
#include "leakcam.h"
#include "led.h"
#include "lightmap.h"
#include "wb.h"

#define SIM_FILE SHOT_DIR "/sim"
#define WB_FIRST_FRAMES 14              /* a lit shot's frames before the kept one while a camera has no kept LED white
                                         * balance yet (wb.c learns after 12) */
#define WB_CAL_ROUNDS 8                 /* a new LED preset: small lit frames measured until grey, at most this many: a
                                         * colour answering the gains 1:1 (the slow end of 1-1.6x, wb.c) takes 7 from
                                         * R/G 0.78 (tests/test150 host) */

struct shot_info shot = { .main = LK_DAYLIGHT, .room_main = LK_DAYLIGHT, .led_main = LK_DARK };

/* the LEDs for a lit shot: white at full, IR off. Measured 2026-11-12 (the same scene and exposure, mean of 255):
 * room light 67 / 23 (cam0 / cam1), IR alone 68 / 25, white + IR 96 / 79: the lenses' IR-cut filters block the IR
 * chain's light, its ~1.8 W was waste (user: "do we need IR light at all?"). Back on with IR-passing lenses */
static unsigned led_percent[2] = { [LED_WHITE] = 100, [LED_IR] = 0 };

/* each camera's last good exposure (time x gain, s; cap.h): the next shot starts from it, so it is usually right at
 * once (2-3 frames with the LEDs on); and the exposure each sensor was left at (the last shot's, LEDs or room light):
 * the cameras open at it, so the light probe after a boot reads the room as the running program would (user
 * 2026-11-12, "add persistence": a cold probe at the 10 ms default read 14 where a warm one read 75). In EXP_FILE for
 * the next boot (on battery every session is a cold start), written when one moved by more than 10 % */
#define EXP_FILE SHOT_DIR "/exposure"
#define SENSOR(c) (JOB_CAMS + (c))              /* exposure[]: [cam] the LED shots', [SENSOR(cam)] the sensor's last */
static float exposure[2 * JOB_CAMS], exposure_saved[2 * JOB_CAMS];

static void exposure_load(void)
{
    FILE *f = fopen(EXP_FILE, "r");
    if (f) {
        if (fscanf(f, "%f %f %f %f", &exposure[0], &exposure[1], &exposure[2], &exposure[3]) < 2)
            memset(exposure, 0, sizeof(exposure));
        fclose(f);
    }
    memcpy(exposure_saved, exposure, sizeof(exposure));
}

static void exposure_keep(void)
{
    bool moved = false;
    for (int i = 0; i < 2 * JOB_CAMS; i++)
        if (exposure[i] > 0 && (exposure_saved[i] <= 0 || fabsf(exposure[i] / exposure_saved[i] - 1.0f) > 0.10f))
            moved = true;
    if (!moved)
        return;
    FILE *f = fopen(EXP_FILE, "w");
    if (!f)
        return;
    fprintf(f, "%f %f %f %f\n", exposure[0], exposure[1], exposure[2], exposure[3]);
    fclose(f);
    memcpy(exposure_saved, exposure, sizeof(exposure));
}

long shot_since_ms(const struct timespec *t0)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (t.tv_sec - t0->tv_sec) * 1000L + (t.tv_nsec - t0->tv_nsec) / 1000000;
}

/* ---------------- the test tokens that change the light ---------------- */

static int sim_lit;                             /* `lit=led` 1, `lit=room` -1, else 0: the lighting forced */
static bool sim_mix;
static bool sim_roomwb = true;                  /* `roomwb=0`: a dim block keeps dim's preset (no light_mix) */
static unsigned sim_pct[2];                     /* `mix=white|ir|none`: the chains for this shot (else led_percent) */

/* the last `<key>` in buf, the text after it; NULL: none */
static const char *last_token(const char *buf, const char *key)
{
    const char *hit = NULL;
    for (const char *q = buf; (q = strstr(q, key)) != NULL; q++)
        hit = q;
    return hit ? hit + strlen(key) : NULL;
}

void shot_sim(char *buf, size_t size)
{
    memset(buf, 0, size);
    int fd = open(SIM_FILE, O_RDONLY);
    if (fd >= 0) {
        off_t end = lseek(fd, 0, SEEK_END);     /* the newest tokens: the console's echo appends */
        lseek(fd, end > (off_t)size - 1 ? end - (off_t)size + 1 : 0, SEEK_SET);
        ssize_t n = read(fd, buf, size - 1);
        close(fd);
        /* the image's file (revision.txt) holds a NUL near its start: strstr() stopped there and a token after it in a
         * short file was never seen (2026-11-20, tests/test161: grabfail written, read back, never fired) */
        for (ssize_t i = 0; i < n; i++)
            if (!buf[i])
                buf[i] = ' ';
    }
    /* `curve`: every grab takes all SHOT_SETTLE + 1 frames and logs each frame's brightness (the brightness after the
     * LEDs went on, at the stored exposure: for tuning cap.h's CAP_*) */
    cap_curve = strstr(buf, "curve") != NULL;
    const char *l = last_token(buf, "lit=");
    sim_lit = !l ? 0 : !strncmp(l, "led", 3) ? 1 : !strncmp(l, "room", 4) ? -1 : 0;
    const char *x = last_token(buf, "mix=");
    sim_mix = x != NULL;
    sim_pct[LED_WHITE] = x && (!strncmp(x, "white", 5) || !strncmp(x, "both", 4)) ? 100 : 0;
    sim_pct[LED_IR] = x && (!strncmp(x, "ir", 2) || !strncmp(x, "both", 4)) ? 100 : 0;
    const char *d = last_token(buf, "kick=");
    cap_kick_frame = d ? (unsigned)strtoul(d, NULL, 10) : 0;
    const char *e = last_token(buf, "tmax=");
    float t = e ? strtof(e, NULL) / 1000.0f : CAP_T_LONG;
    cap_t_max = t < CAP_T_FRAME ? CAP_T_FRAME : t > CAP_T_TOP ? CAP_T_TOP : t;
    const char *g = last_token(buf, "target=");
    unsigned tg = g ? (unsigned)strtoul(g, NULL, 10) : CAP_TARGET_DEFAULT;
    cap_target = tg < 60 ? 60 : tg > 160 ? 160 : tg;
    const char *w = last_token(buf, "roomwb=");
    sim_roomwb = !w || *w != '0';
    const char *p = last_token(buf, "ledpct=");
    if (p) {                                    /* the white chain at that power, the IR chain as mix= says */
        unsigned v = (unsigned)strtoul(p, NULL, 10);
        sim_pct[LED_WHITE] = v > 100 ? 100 : v;
        if (!sim_mix)
            sim_pct[LED_IR] = led_percent[LED_IR];
        sim_mix = true;
    }
}

/* ---------------- the cameras ---------------- */

/* The cameras stay open for the program's life: VICAP init/deinit per check left threads and kernel heap behind
 * (2026-11-12: 36 threads and 1.87 of ~7.3 MB kernel heap left after ~20 checks, then the job hung; cam_shot never
 * showed it, its process ends after one picture). A check only starts and stops the stream. A failed grab ends the
 * program (the callers' fatal): closing and opening them again lost ~4.3 KB of the kernel heap a time inside
 * RT-Smart's objects for Canaan's locks (futexes, mutexes: freed only at the program's exit) and broke it up, after
 * 7-12 reopens no JPEG memory and no threads (tests/test160); the BL616 retries on a fresh K230 (user 2026-11-19,
 * decided: "lets just exit program", DESIGN.md 5.3.30). */
static struct cap_cam cams[JOB_CAMS];
static int ncams = -1;                  /* open: 0..JOB_CAMS (the cameras that answered); -1: to open */
static pthread_mutex_t cam_mu = PTHREAD_MUTEX_INITIALIZER;

static void mic_first(void)
{
    audio_open();
}

static int open_cams(void)
{
    static bool loaded;
    if (!loaded) {
        exposure_load();
        wb_load();
        loaded = true;
    }
    memset(cams, 0, sizeof(cams));
    for (int i = 0; i < JOB_CAMS; i++) {
        cams[i].node = (unsigned)i;
        cams[i].exp = exposure[SENSOR(i)];
    }
    /* the microphone right after the VB init, before the camera pipelines (cap.h cap_vb_up: its kernel threads need
     * two 320 KB blocks of the kernel heap); the codec's ~2 s power-up still runs beside the cameras' start and the
     * check, so a video's sound starts with its pictures (test148) */
    cap_vb_up = mic_first;
    int rc = cap_open_all(cams, JOB_CAMS, JOB_W, JOB_H);
    cap_vb_up = NULL;
    if (rc == 0)
        return JOB_CAMS;
    audio_close();                      /* before the VB exit */
    cap_close_all(cams, JOB_CAMS);
    wb_cams_closed();
    /* one camera missing or broken stops the shared open: find the ones that answer, then open those together */
    unsigned ok[JOB_CAMS];
    int n = 0;
    for (int i = 0; i < JOB_CAMS; i++) {
        struct cap_cam one;
        memset(&one, 0, sizeof(one));
        one.node = (unsigned)i;
        if (cap_open_all(&one, 1, JOB_W, JOB_H) == 0)
            ok[n++] = (unsigned)i;
        cap_close_all(&one, 1);
        wb_cams_closed();
    }
    memset(cams, 0, sizeof(cams));
    for (int i = 0; i < n; i++) {
        cams[i].node = ok[i];
        cams[i].exp = exposure[SENSOR(ok[i])];
    }
    cap_vb_up = mic_first;
    rc = n ? cap_open_all(cams, n, JOB_W, JOB_H) : 0;
    cap_vb_up = NULL;
    if (rc != 0) {
        audio_close();
        cap_close_all(cams, n);
        wb_cams_closed();
        return 0;
    }
    logmsg("job: %d of %d cameras answer", n, JOB_CAMS);
    return n;
}

void shot_lock(void)
{
    pthread_mutex_lock(&cam_mu);
}

void shot_unlock(void)
{
    pthread_mutex_unlock(&cam_mu);
}

int shot_cams(struct cap_cam **c)
{
    if (ncams <= 0)                     /* 0: none answered last time: tried again (it stuck at 0 for good, 2026-11-19) */
        ncams = open_cams();
    *c = cams;
    return ncams;
}

int shot_open(void)
{
    pthread_mutex_lock(&cam_mu);
    if (ncams < 0)
        ncams = open_cams();
    int n = ncams;
    pthread_mutex_unlock(&cam_mu);
    return n;
}

/* ---------------- the kept frame ---------------- */

/* every kept frame of a shot: a lit one measured for the LEDs' white balance first (wb.c wb_measure), then the
 * caller's */
struct lit_tap {
    cap_frame_fn fn;
    void *ctx;
};

/* the picture's brightness per block of the light map (a sparse sample): the colour shifts' scale */
static void frame_blocks(const uint8_t *y, unsigned w, unsigned h, unsigned stride, uint8_t out[FLK_GH][FLK_GW])
{
    unsigned step = w >= 1280 ? 16 : 4;
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            unsigned sum = 0, n = 0;
            for (unsigned yy = r * h / FLK_GH; yy < (r + 1) * h / FLK_GH; yy += step)
                for (unsigned x = c * w / FLK_GW; x < (c + 1) * w / FLK_GW; x += step, n++)
                    sum += y[yy * stride + x];
            out[r][c] = (uint8_t)(n ? sum / n : 0);
        }
}

static void lit_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride, const void *frame,
                      void *ctx)
{
    const struct lit_tap *t = ctx;
    memset(shot.seen[c->slot], 0, sizeof(shot.seen[c->slot]));
    if (shot.lit[c->slot])
        wb_measure(y, uv, c->fw, c->fh, stride, shot.seen[c->slot]);
    /* the blocks in another kind of light than the ISP's preset: their colour moved to their own kind's preset on the
     * UV plane before the JPEG (lightmap.c; mapped uncached: the encoder reads these bytes) */
    uint16_t g[LK_KINDS][2];
    bool have[LK_KINDS];
    uint8_t by[FLK_GH][FLK_GW];
    uint16_t own[FLK_GH][FLK_GW][2];
    float du[FLK_GH][FLK_GW], dv[FLK_GH][FLK_GW];
    unsigned s = c->slot;
    wb_table(g, have);
    frame_blocks(y, c->fw, c->fh, stride, by);
    bool mix = shot.lit[s] && sim_roomwb && shot.light[s].flk_rc != -2;    /* -2: no probe, the room's part unknown */
    memset(shot.share[s], 0, sizeof(shot.share[s]));
    if (mix)
        light_share(shot.light[s].y, shot.ambient_exp[s], by, shot.exp[s], shot.share[s]);
    light_mix(shot.kinds[s], shot.room_kinds[s], mix ? shot.share[s] : NULL, g, have, own);
    static const uint16_t none[2] = { 0, 0 };
    light_shifts(own, have[shot.main] ? g[shot.main] : none, by, du, dv);
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    if (light_apply((uint8_t *)uv, c->fw, c->fh, stride, du, dv))
        logmsg("job: cam%u colour per block (main %s) in %ld ms", c->slot, light_kind_name(shot.main),
               shot_since_ms(&ts));
    if (t->fn)
        t->fn(c, y, uv, stride, frame, t->ctx);
}

/* a calibration frame: only measured (wb.c pulls the LED preset towards grey) */
static void wb_frame(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride, const void *frame,
                     void *ctx)
{
    (void)frame;
    (void)ctx;
    wb_measure(y, uv, c->fw, c->fh, stride, shot.seen[c->slot]);
}

/* each camera's blocks' kinds from the last probe; the kind lighting most of both pictures: the most blocks, ties to
 * the brighter. In the room's light (leds false) a dark block takes the main kind (no LEDs: no LED preset for it) */
static int kinds_main(const struct cap_cam *c, int n, bool leds, const struct shot_run *run,
                      uint8_t kinds[JOB_CAMS][FLK_GH][FLK_GW])
{
    unsigned cnt[LK_KINDS] = { 0 }, sum[LK_KINDS] = { 0 };
    for (int i = 0; i < n; i++) {
        unsigned s = c[i].slot;
        struct light_probe p;
        memcpy(p.y, shot.light[s].y, sizeof(p.y));
        memcpy(p.u, shot.light[s].u, sizeof(p.u));
        memcpy(p.v, shot.light[s].v, sizeof(p.v));
        p.exp = shot.light[s].flk_rc == -2 ? 0 : shot.ambient_exp[s];  /* no probe: every block dark */
        p.gain_r = (uint16_t)shot.probe_gains[0];   /* the gains the probe ran under: the last shot's kind's */
        p.gain_b = (uint16_t)shot.probe_gains[1];
        p.flk = shot.light[s].flk;
        p.flk_rc = shot.light[s].flk_rc;
        light_kinds(&p, leds, kinds[s]);
        /* the net's kind of the room's light where it names one (daylight, a warm or a cold lamp). Not under the LEDs:
         * there a block is dark or dim by its level, a measurement (the rules') */
        for (int r = 0; r < FLK_GH && !leds && (run->net & NET_KIND); r++)
            for (int k = 0; k < FLK_GW; k++)
                if (run->net_kinds[s][r][k] >= LK_DAYLIGHT && run->net_kinds[s][r][k] < LK_KINDS)
                    kinds[s][r][k] = run->net_kinds[s][r][k];
        for (int r = 0; r < FLK_GH; r++)
            for (int k = 0; k < FLK_GW; k++)
                if ((leds || kinds[s][r][k] != LK_DARK) && !((c[i].lamp_mask >> (r * FLK_GW + k)) & 1u)) {
                    /* a lamp in view (vicap_cap.c lamp_mask) is not the room's light colour: not counted */
                    cnt[kinds[s][r][k]]++;
                    sum[kinds[s][r][k]] += p.y[r][k];
                }
    }
    int best = -1;
    for (int k = 0; k < LK_KINDS; k++)
        if (cnt[k] && (best < 0 || cnt[k] > cnt[best] || (cnt[k] == cnt[best] && sum[k] > sum[best])))
            best = k;
    if (best < 0)
        best = leds ? LK_DARK : LK_DAYLIGHT;
    for (int i = 0; i < n && !leds; i++)
        for (int r = 0; r < FLK_GH; r++)
            for (int k = 0; k < FLK_GW; k++)
                if (kinds[c[i].slot][r][k] == LK_DARK)
                    kinds[c[i].slot][r][k] = (uint8_t)best;
    return best;
}

/* ---------------- the steps ---------------- */

void shot_probe(struct cap_cam *c, int n, struct shot_run *r)
{
    wb_now(&shot.probe_gains[0], &shot.probe_gains[1]);   /* the probe frame comes out under these (lightmap.c divides
                                                            * them out) */
    r->net = 0;
    r->probed = cap_ambient(c, n, CAP_FRAME_TIMEOUT_MS) == 0;
    /* the room's flicker with the LEDs still off (DESIGN.md 5.3.21 "Flicker"): 2 frames at 2 ms x 8 */
    struct timespec tf;
    clock_gettime(CLOCK_MONOTONIC, &tf);
    /* skipped when the light probe already says it is too dark: the flicker frames' brightness is the probe's scaled
     * by the exposures (2026-11-18, the dark room: 332-628 ms for "dark", a long frame still in flight first) */
    bool lit_room = false;
    for (int i = 0; i < n; i++)
        if (c[i].ambient_exp > 0 && c[i].ambient * (CAP_FLK_T * CAP_FLK_G) / c[i].ambient_exp >= (float)FLK_DARK)
            lit_room = true;
    for (int i = 0; i < n; i++) {
        memset(&c[i].flk, 0, sizeof(c[i].flk));
        c[i].flk_rc = -1;
    }
    if (r->probed && lit_room && cap_flicker(c, n, CAP_FRAME_TIMEOUT_MS) != 0)
        logmsg("job: flicker: no frames");
    shot.flk_ms = shot_since_ms(&tf);
    for (int i = 0; i < n; i++) {
        unsigned s = c[i].slot;
        shot.light[s].flk = c[i].flk;
        shot.light[s].flk_rc = r->probed ? c[i].flk_rc : -2;
        shot.lamp[s] = r->probed ? c[i].lamp_mask : 0;
        memcpy(shot.light[s].y, c[i].blk_y, sizeof(shot.light[s].y));
        memcpy(shot.light[s].u, c[i].blk_u, sizeof(shot.light[s].u));
        memcpy(shot.light[s].v, c[i].blk_v, sizeof(shot.light[s].v));
        logmsg("job: flicker: cam%u %s %.0f Hz %.1f %% (mean %u%s) in %ld ms", s,
               shot.light[s].flk_rc ? "dark" : c[i].flk.hz > 0 ? "flicker" : "steady", c[i].flk.hz,
               c[i].flk.strength, c[i].flk.mean, lit_room ? "" : ", skipped: the probe was dark", shot.flk_ms);
    }
}

/* the exposure (time x gain, s) at which the room's light alone reaches the target, from the probe's metered
 * brightness */
static float room_need(const struct cap_cam *c)
{
    return c->ambient < CAP_BLACK ? 1e9f : c->ambient_exp * powf((float)CAP_TARGET / (float)c->ambient, 2.0f);
}

int shot_lights(struct cap_cam *c, int n, struct shot_run *r)
{
    bool forced = sim_lit || cap_curve || !r->probed;   /* a test token, or no probe frame: the safe way, lit */
    bool rule_leds = false;                     /* what the rules alone say, on their own metering */
    for (int i = 0; i < n; i++)
        rule_leds = rule_leds || room_need(&c[i]) > CAP_AMBIENT_MAX;
    /* the net's metering: its blocks with a light into the camera left out, in the probe's brightness (the mean of
     * the other blocks' means; all of them a light: every block, as frame_mean()) and in the shot's frames */
    for (int i = 0; i < n && (r->net & NET_METER); i++) {
        unsigned s = c[i].slot, sum = 0, cnt = 0, all = 0, was = c[i].ambient;
        uint16_t rule = c[i].lamp_mask, mask = r->net_lamp[s];
        if (mask == (1u << (FLK_GH * FLK_GW)) - 1)
            mask = 0;
        for (int b = 0; b < FLK_GH * FLK_GW; b++) {
            all += c[i].blk_y[b / FLK_GW][b % FLK_GW];
            if (!((mask >> b) & 1u))
                sum += c[i].blk_y[b / FLK_GW][b % FLK_GW], cnt++;
        }
        c[i].lamp_mask = shot.lamp[s] = r->net_lamp[s];
        c[i].ambient = cnt ? sum / cnt : all / (FLK_GH * FLK_GW);
        logmsg("job: net sets cam%u's metering: without blocks %03x, room %u (the rules: %03x, %u)", s,
               r->net_lamp[s], c[i].ambient, rule, was);
    }
    bool net_leds = (r->net & NET_LEDS) && !forced;
    bool leds = sim_lit ? sim_lit > 0 : cap_curve || !r->probed;
    for (int i = 0; i < n && !leds; i++) {
        float need = room_need(&c[i]);
        if (need > CAP_AMBIENT_MAX && sim_lit >= 0 && !net_leds)
            leds = true;
        else                                    /* the room's light: this exposure, corrected by the grab */
            c[i].exp = need < CAP_T_MAX * CAP_G_MAX ? need : CAP_T_MAX * CAP_G_MAX;
    }
    if (net_leds) {
        leds = r->net_leds;
        logmsg("job: net sets the LEDs: %s (the rules: %s)", leds ? "on" : "off", rule_leds ? "on" : "off");
    }
    for (int i = 0; i < n; i++) {
        shot.ambient[c[i].slot] = c[i].ambient;
        shot.ambient_exp[c[i].slot] = c[i].ambient_exp;
        if (leds)
            c[i].exp = exposure[c[i].slot];
    }
    r->leds = leds;
    r->pct = sim_mix ? sim_pct : led_percent;
    clock_gettime(CLOCK_MONOTONIC, &r->t0);
    shot.led[LED_WHITE] = leds ? r->pct[LED_WHITE] : 0;
    shot.led[LED_IR] = leds ? r->pct[LED_IR] : 0;
    if (leds && led_set(true, r->pct, 0) < 0)
        logmsg("job: LEDs not on: the shot without full illumination");
    if (leds)
        cap_lit(n);
    /* the white balance: the preset of the kind lighting most of the picture (lightmap.c), on both cameras from the
     * first frame (wb.c); the other blocks moved to their own kind's in lit_frame */
    shot.room_main = kinds_main(c, n, false, r, shot.room_kinds);
    if (leds)
        shot.main = shot.led_main = kinds_main(c, n, true, r, shot.kinds);
    else
        shot.main = shot.room_main, memcpy(shot.kinds, shot.room_kinds, sizeof(shot.kinds));
    /* what the kinds came from, every grab (videos have no shot line: test150 2026-11-19, a video in the 100 % dark
     * room took "dim" where its check took "dark", and nothing said why) */
    for (int i = 0; i < n; i++) {
        unsigned s = c[i].slot, ymax = 0;
        char map[FLK_GH * FLK_GW + 1];
        for (int b = 0; b < FLK_GH * FLK_GW; b++) {
            unsigned y = shot.light[s].y[b / FLK_GW][b % FLK_GW];
            ymax = y > ymax ? y : ymax;
            map[b] = LK_LETTERS[shot.kinds[s][b / FLK_GW][b % FLK_GW] % LK_KINDS];
        }
        map[FLK_GH * FLK_GW] = 0;
        logmsg("job: light cam%u: probe %.1f ms (flicker rc %d), brightest block %u, kinds %s, lamps %03x, main %s", s,
               shot.ambient_exp[s] * 1000, shot.light[s].flk_rc, ymax, map, c[i].lamp_mask,
               light_kind_name(shot.main));
    }
    wb_kind(shot.main);
    int rc = 0, rounds = 0;
    if (leds && !wb_known()) {                  /* no preset for this kind yet: frames for the automatic to settle and
                                                 * be learnt this once (small frames: cheap) */
        cap_light_frames = WB_FIRST_FRAMES;
        rc = cap_grab_all(c, n, 1, SHOT_SETTLE + WB_FIRST_FRAMES, CAP_FRAME_TIMEOUT_MS);
        if (rc == 0)
            rc = cap_release_all(c, n, NULL, NULL);
        if (rc == 0 && !wb_known())
            wb_take();                          /* not settled in time: the calibration starts from its last gains */
    }
    /* a new LED preset calibrated to grey before the picture (wb.c wb_measure; user 2026-11-19: "produce another white
     * balance calibration for dark profile"): small lit frames, each SHOT_LIT_FRAMES after the last one measured, so
     * the moved gains are in it */
    wb_moved();
    while (leds && rc == 0 && wb_calibrating() && rounds < WB_CAL_ROUNDS) {
        cap_light_frames = SHOT_LIT_FRAMES;
        rc = cap_grab_all(c, n, 1, SHOT_SETTLE, CAP_FRAME_TIMEOUT_MS);
        if (rc == 0)
            rc = cap_release_all(c, n, wb_frame, NULL);
        rounds++;
        if (!wb_moved())
            break;
    }
    if (leds)
        logmsg("job: white balance %s: %d calibration rounds%s", light_kind_name(shot.main), rounds,
               wb_calibrating() ? ", not grey yet" : "");
    return rc;
}

static void leds_off(const struct shot_run *r)
{
    led_set(false, r->pct, 0);
    wb_kind(shot.room_main);
}

int shot_kept(struct cap_cam *c, int n, struct shot_run *r, int rc, bool stream, cap_frame_fn fn, void *ctx)
{
    cap_light_frames = 0;
    if (r->leds && !stream)
        leds_off(r);                            /* before the frames are worked on (a native JPEG: ~1 s) */
    clock_gettime(CLOCK_REALTIME, &shot.at);    /* the moment, for the pictures' X-Taken and EXIF */
    shot.led_ms = r->leds ? (unsigned)shot_since_ms(&r->t0) : 0;
    for (int i = 0; i < n; i++) {
        unsigned s = c[i].slot;
        shot.frames[s] = c[i].frames;
        shot.tries[s] = c[i].tries;
        shot.stacked[s] = c[i].stacked;
        shot.lit[s] = r->leds;
        shot.exp[s] = c[i].exp;
        shot.mean[s] = c[i].mean;
        if (rc == 0 && r->leds)
            exposure[s] = c[i].exp;             /* the LED exposure: the next lit shot starts from it */
        if (rc == 0)
            exposure[SENSOR(s)] = c[i].exp;     /* where the sensor stays: the next probe's */
        if (cap_curve) {                        /* the test's curve: every frame's brightness */
            char t[3 * 64 + 1];
            size_t k = 0;
            for (unsigned f = 0; f < c[i].frames && f < sizeof(c[i].trace); f++)
                k += (size_t)snprintf(t + k, sizeof(t) - k, "%u ", c[i].trace[f]);
            logmsg("job: curve cam%u: %s", s, t);
        }
    }
    if (rc == 0) {
        exposure_keep();
        wb_keep();
    }
    struct lit_tap tap = { fn, ctx };
    if (cap_release_all(c, n, rc == 0 ? lit_frame : NULL, &tap) != 0)
        rc = -1;
    if (rc == 0 && r->leds)
        wb_keep();                              /* the LEDs' gains the frames moved (wb_measure) */
    if (rc != 0 && r->leds && stream)
        leds_off(r);                            /* no stream follows a failed shot */
    return rc;
}

/* a stream starts: its frames counted from here, the test's exposure kick armed (`kick=<n>`, shot_sim) */
static void stream_begin(struct cap_cam *c, int n)
{
    for (int i = 0; i < n; i++)
        c[i].follow_n = c[i].follows = 0;
}

/* ... and ends: where the exposures went (the next shot starts from them), what the following did */
static void stream_end(struct cap_cam *c, int n, bool leds)
{
    for (int i = 0; i < n; i++) {
        if (leds)
            exposure[c[i].slot] = c[i].exp;
        exposure[SENSOR(c[i].slot)] = c[i].exp;
        logmsg("job: stream cam%u: %u frames, %u exposure steps, mean %u at the last one measured, exposure %.1f ms",
               c[i].slot, c[i].follow_n, c[i].follows, c[i].mean, c[i].exp * 1000);
    }
    exposure_keep();
}

int shot_stream(struct cap_cam *c, int n, struct shot_run *r, unsigned more, unsigned more_ms, cap_frame_fn fn,
                void *ctx)
{
    stream_begin(c, n);
    int rc = cap_stream(c, n, more, more_ms, 0, fn, ctx, CAP_FRAME_TIMEOUT_MS);
    stream_end(c, n, r->leds);
    if (r->leds)
        leds_off(r);
    wb_keep();                                  /* the frames taught a missing white balance preset, moved the room's */
    return rc;
}

void shot_session_begin(struct cap_cam *c, int n)
{
    wb_kind(shot.led_main);                     /* the last lit shot's kind (no probe here) */
    if (led_set(true, led_percent, 0) < 0)
        logmsg("focus: LEDs not on");
    for (int i = 0; i < n; i++)
        c[i].exp = exposure[c[i].slot];
    stream_begin(c, n);
}

void shot_session_end(struct cap_cam *c, int n)
{
    stream_end(c, n, true);
    led_set(false, led_percent, 0);
    wb_kind(shot.room_main);
    wb_keep();                                  /* a session's frames taught a missing white balance preset */
}
