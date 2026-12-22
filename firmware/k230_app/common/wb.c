/*
 * The cameras' white balance: one kept preset per light kind (lightmap.h: dark, dim, daylight, warm lamp, gas
 * discharge), the same for both cameras; only the exposure follows the scene (wb.h; DESIGN.md 5.3.21; user
 * 2026-11-13: "can you persist settings so it find faster next time?", "do it, reverse engineer"; 2026-11-14: "maybe we
 * should not recalibrate white balance all the time? only exposure", "keep two presets one with led lighting and
 * another with native lighting"; 2026-11-19: "finally make 4..5 profiles and apply per block", "clearly previous 70%
 * dark color correction doesnt apply").
 *
 * The ISP library's automatic white balance (closed: libisp.a, awb_ctrl.o) sets three things per camera, each through
 * a global function called from other objects, so the linker's --wrap puts ours in between (skill
 * k230-vicap-isp-patch 3). Found by disassembly (cameric_isp_wb.o, cameric_isp_ccm.o, 2026-11-13); a0 = the CamerIc
 * handle of one ISP (one per camera), a1 = uint16 values:
 *   CamerIcIspWbSetGains                 4: red, green-red, green-blue, blue (1024 = 1.0 as read on the board)
 *   CamerIcIspSetCrossTalkCoefficients   9: the colour-correction matrix of the light the AWB found
 *   CamerIcIspSetCrossTalkOffset         3: its offsets
 * The gains alone are not the state: with the LED gains and the room's matrix the J4 camera came out warm (red
 * 1.40 x blue).
 *
 * Left to itself the AWB judges each camera's own scene: the two cameras came out one warmer, one colder in the same
 * room (a bright screen in one's view), it needs frames to follow the LEDs going on (blue at the 2nd-3rd frame), and
 * it runs only every 3rd-4th frame. So:
 *   - a kind with a kept preset: every round of the AWB gets the preset in place of its own, on both cameras, and
 *     wb_kind() sets it at once when the kind changes. The colours are the same from shot to shot and from camera to
 *     camera;
 *   - a kind without one: the AWB runs. Once every open camera had LEARN rounds in that light with steady gains, their
 *     mean gains (matrix and offsets: the first camera's) are that kind's preset, used from the next round and written
 *     to WB_FILE by wb_keep() (from the job's thread);
 *   - the LEDs' kinds (dark, dim) are then corrected by the lit pictures themselves (wb_measure below: the AWB's guess
 *     under our LEDs alone was cyan) until the white ceiling is grey, then stay (the LEDs' light never changes; dim's
 *     room part is its own kind's: the 70 % dark room's preset did not suit the 100 % dark one). A preset not yet
 *     grey asks for the job's calibration (wb_calibrating: lit frames until grey within one check);
 *   - the room's kinds (daylight, warm, cold) follow the AWB very slowly (user: "make it very slowly adjusting or
 *     fixed"): each steady round moves the kind's gains by 1/FOLLOW of the difference, both cameras pulling on the one
 *     preset: about two minutes of live video for a new light, a leak check's few frames move nothing to see. Written
 *     again when it moved by 3 %.
 *   - a room kind learns and follows only gains that fit its light (fits(): a warm lamp's red / blue is LK_WARM_RB or
 *     more, daylight's and a cold lamp's less). The streams run all day on USB power and the kind stays the last
 *     probe's until the next one, so a lamp switched on in between pulled the presets into each other (2026-12-22,
 *     tests/test166: daylight r 1044 b 2448, warm r 1354 b 1847). A kept preset that does not fit is not read: that
 *     kind is learnt anew.
 * A preset is learnt anew only when its line is gone or does not fit (the file removed on the console: all anew). The two-light file of
 * before (/sdcard/leakcam/wb.presets, room + LEDs learnt in the bench's 70 % dark room) is not read.
 * The cameras are told apart by their handles in the order they first set gains (dev 0 first).
 */
#include "wb.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "leakcam.h"

#ifndef WB_FILE                         /* the host test (tests/test150) names its own */
#define WB_FILE "/sdcard/leakcam/wb.kinds"  /* LK_KINDS lines: gains 4, matrix 9, offsets 3, grey (1: calibrated) */
#endif
#define CAMS    2
#define LEARN   4                       /* the AWB's rounds in a light before its result counts as settled (~14 frames) */
#define FOLLOW  512                     /* a room kind's preset: 1/FOLLOW of the way to the AWB's gains per steady round */
#define NG      4
#define NM      9
#define NO      3
#define LED_KIND(k) ((k) == LK_DARK || (k) == LK_DIM)

struct wbset {
    uint16_t g[NG], m[NM], o[NO];
};

static void *handle[CAMS];
static struct wbset preset[LK_KINDS], last[CAMS], learnt[CAMS];
static bool have[LK_KINDS], preset_mo[LK_KINDS];    /* a preset; ... with a matrix and offsets */
static bool grey[LK_KINDS];                         /* an LED kind's preset calibrated to grey */
static bool have_m[CAMS], have_o[CAMS];             /* last[] holds a matrix / offsets (the AWB set them at least once) */
static bool settled[CAMS];
static uint32_t follow_q8[LK_KINDS][NG];            /* a room kind's gains x 256: the slow follow's fractions */
static uint16_t saved[LK_KINDS][NG];
static volatile int cur = LK_DAYLIGHT;              /* the kind the cameras are in now */
static volatile bool named;                         /* a probe has named the light (wb_kind): before it nothing is
                                                     * learnt. The start's frames taught "daylight" the lamp's warm
                                                     * gains (r 1041 b 2380, test150 2026-11-19) */
static volatile bool dirty, moved;
static volatile unsigned calls[CAMS];               /* the AWB's gain calls since the kind changed */

int __real_CamerIcIspWbSetGains(void *h, const uint16_t *g);
int __real_CamerIcIspSetCrossTalkCoefficients(void *h, const uint16_t *m);
int __real_CamerIcIspSetCrossTalkOffset(void *h, const uint16_t *o);

static int cam_of(void *h, bool add)
{
    for (int i = 0; i < CAMS; i++) {
        if (handle[i] == h)
            return i;
        if (!handle[i] && add) {
            handle[i] = h;
            return i;
        }
    }
    return -1;
}

void wb_cams_closed(void)
{
    for (int i = 0; i < CAMS; i++) {
        handle[i] = NULL;
        settled[i] = false;
        calls[i] = 0;
    }
}

/* gains this kind's light can need: gain blue / gain red is the light's red / blue as the sensor sees it (lightmap.c
 * warm_rb judges the kind by the same number) */
static bool fits(int kind, const uint16_t *g)
{
    if (LED_KIND(kind))
        return true;
    bool warm = (float)g[3] >= LK_WARM_RB * (float)g[0];
    return warm == (kind == LK_WARM);
}

static bool near(const uint16_t *a, const uint16_t *b, int n, unsigned permille)
{
    for (int i = 0; i < n; i++) {
        unsigned d = a[i] > b[i] ? a[i] - b[i] : b[i] - a[i];
        if (d * 1000u > (unsigned)b[i] * permille)
            return false;
    }
    return true;
}

/* every open camera settled in this light: their mean gains, the first one's matrix and offsets */
static void learn(int kind)
{
    int n = 0, first = -1;
    unsigned sum[NG] = {0};
    for (int c = 0; c < CAMS; c++) {
        if (!handle[c])
            continue;
        if (!settled[c])
            return;
        for (int i = 0; i < NG; i++)
            sum[i] += learnt[c].g[i];
        first = first < 0 ? c : first;
        n++;
    }
    if (!n)
        return;
    preset[kind] = learnt[first];
    for (int i = 0; i < NG; i++)
        preset[kind].g[i] = (uint16_t)(sum[i] / (unsigned)n);
    preset_mo[kind] = have_m[first] && have_o[first];
    have[kind] = dirty = true;
    grey[kind] = false;
}

bool wb_take(void)
{
    int k = cur;
    if (!named || have[k] || !LED_KIND(k))
        return false;
    for (int c = 0; c < CAMS; c++)
        if (handle[c]) {
            if (!last[c].g[1])
                return false;               /* the automatic never set this camera's gains: nothing to start from */
            learnt[c] = last[c];
            settled[c] = true;
        }
    learn(k);
    if (have[k])
        logmsg("wb: %s taken unsettled: r %u b %u, to be calibrated", light_kind_name(k), preset[k].g[0], preset[k].g[3]);
    return have[k];
}

int __wrap_CamerIcIspWbSetGains(void *h, const uint16_t *g)
{
    int c = h && g ? cam_of(h, true) : -1;
    if (c < 0)
        return __real_CamerIcIspWbSetGains(h, g);
    bool steady = near(g, last[c].g, NG, 10);
    memcpy(last[c].g, g, sizeof(last[c].g));
    int k = cur;
    if (named && !have[k] && ++calls[c] >= LEARN && g[1] && steady && fits(k, g)) {
        learnt[c] = last[c];
        settled[c] = true;
        learn(k);
    }
    if (have[k] && !LED_KIND(k) && g[1] && steady && fits(k, g)) {   /* a room kind drifts (the day, the lamps): followed slowly */
        for (int i = 0; i < NG; i++) {
            if (!follow_q8[k][i])
                follow_q8[k][i] = (uint32_t)preset[k].g[i] << 8;
            follow_q8[k][i] = (uint32_t)((int32_t)follow_q8[k][i] +
                                         (((int32_t)g[i] << 8) - (int32_t)follow_q8[k][i]) / FOLLOW);
            preset[k].g[i] = (uint16_t)(follow_q8[k][i] >> 8);
        }
        if (!near(preset[k].g, saved[k], NG, 30))
            dirty = true;
    }
    return __real_CamerIcIspWbSetGains(h, have[k] ? preset[k].g : g);
}

int __wrap_CamerIcIspSetCrossTalkCoefficients(void *h, const uint16_t *m)
{
    int c = h && m ? cam_of(h, false) : -1;
    if (c < 0)
        return __real_CamerIcIspSetCrossTalkCoefficients(h, m);
    memcpy(last[c].m, m, sizeof(last[c].m));
    have_m[c] = true;
    int k = cur;
    return __real_CamerIcIspSetCrossTalkCoefficients(h, have[k] && preset_mo[k] ? preset[k].m : m);
}

int __wrap_CamerIcIspSetCrossTalkOffset(void *h, const uint16_t *o)
{
    int c = h && o ? cam_of(h, false) : -1;
    if (c < 0)
        return __real_CamerIcIspSetCrossTalkOffset(h, o);
    memcpy(last[c].o, o, sizeof(last[c].o));
    have_o[c] = true;
    int k = cur;
    return __real_CamerIcIspSetCrossTalkOffset(h, have[k] && preset_mo[k] ? preset[k].o : o);
}

/* An LED kind's preset judged by the picture, not by the ISP (user 2026-11-18: "damn white balance needs to be tuned
 * big time", "room is dark now ... dominance of led lights in white balance"): the AWB's guess kept for the LEDs was
 * red 1056 / blue 2331, the lit ceiling came out R 37 G 127 B 169 (cyan). The scene under our own light is mostly the
 * white ceiling, so grey on average: each lit frame's mean colour (Y 24-245, a sparse sample) moves the preset's red
 * and blue gains by (G/R)^STEP_POW and (G/B)^STEP_POW, a step at most 0.85-1.18 (each camera once per frame measured:
 * the two pull on the one preset). The picture's colour answers 1-1.6x the gain's change (test154: the full ratio from
 * both cameras swung R/G 0.82 -> 1.23 -> 0.61 -> 2.31 -> 0.29; ^0.2 took 3-4 checks from 0.83 to 0.97); ^0.3 lands in
 * 1-3. Grey within 2 %: done, the preset marked calibrated. */
#define GREY_PERMILLE 20
#define GAIN_MIN 256
#define GAIN_MAX 4000
#define STEP_POW 0.3f

static uint16_t step_gain(uint16_t g, float f)
{
    f = powf(f, STEP_POW);
    f = f < 0.85f ? 0.85f : f > 1.18f ? 1.18f : f;
    float v = (float)g * f;
    return (uint16_t)(v < GAIN_MIN ? GAIN_MIN : v > GAIN_MAX ? GAIN_MAX : v);
}

void wb_measure(const uint8_t *y, const uint8_t *uv, unsigned w, unsigned h, unsigned stride, unsigned seen[3])
{
    seen[0] = seen[1] = seen[2] = 0;
    int k = cur;
    if (!y || !uv || !LED_KIND(k) || !have[k] || w < 32 || h < 32)
        return;
    unsigned step = w >= 1280 ? 16 : 4;
    double sy = 0, su = 0, sv = 0;
    unsigned n = 0;
    for (unsigned r = 0; r < h; r += step)
        for (unsigned x = 0; x < w; x += step) {
            unsigned l = y[r * stride + x];
            if (l < 24 || l > 245)
                continue;
            const uint8_t *c = uv + (r / 2) * stride + (x & ~1u);
            sy += l;
            su += (int)c[0] - 128;
            sv += (int)c[1] - 128;
            n++;
        }
    if (n < 100)
        return;
    float my = (float)(sy / n), mu = (float)(su / n), mv = (float)(sv / n);
    float R = my + 1.402f * mv, G = my - 0.344f * mu - 0.714f * mv, B = my + 1.772f * mu;
    if (R < 4 || G < 4 || B < 4)
        return;
    seen[0] = (unsigned)(R + 0.5f);
    seen[1] = (unsigned)(G + 0.5f);
    seen[2] = (unsigned)(B + 0.5f);
    uint16_t r0 = preset[k].g[0], b0 = preset[k].g[3];
    if (R * 1000 > G * (1000 - GREY_PERMILLE) && R * 1000 < G * (1000 + GREY_PERMILLE) &&
        B * 1000 > G * (1000 - GREY_PERMILLE) && B * 1000 < G * (1000 + GREY_PERMILLE)) {
        if (!grey[k])
            grey[k] = dirty = true;
        return;
    }
    preset[k].g[0] = step_gain(r0, G / R);
    preset[k].g[3] = step_gain(b0, G / B);
    dirty = moved = true;
    for (int c = 0; c < CAMS; c++)              /* at once: the next calibration frame shows the step */
        if (handle[c])
            __real_CamerIcIspWbSetGains(handle[c], preset[k].g);
    logmsg("wb: %s frame R %.0f G %.0f B %.0f: the gains r %u -> %u, b %u -> %u", light_kind_name(k), R, G, B, r0,
           preset[k].g[0], b0, preset[k].g[3]);
}

bool wb_calibrating(void)
{
    int k = cur;
    return LED_KIND(k) && have[k] && !grey[k];
}

bool wb_moved(void)
{
    bool m = moved;
    moved = false;
    return m;
}

void wb_load(void)
{
    FILE *f = fopen(WB_FILE, "r");
    if (!f)
        return;
    for (int l = 0; l < LK_KINDS; l++) {
        struct wbset s;
        uint16_t *v = s.g;                      /* g, m, o: 16 uint16 in a row, then grey; zeros: no preset yet */
        int n = 0;
        unsigned x, cal = 0;
        while (n < NG + NM + NO && fscanf(f, "%u", &x) == 1 && x < 65536)
            v[n++] = (uint16_t)x;
        if (fscanf(f, "%u", &cal) != 1)
            break;
        if (n == NG + NM + NO && s.g[1] && !fits(l, s.g))
            logmsg("wb: the kept %s preset r %u b %u is another light's: dropped", light_kind_name(l), s.g[0], s.g[3]);
        else if (n == NG + NM + NO && s.g[1]) {
            preset[l] = s;
            have[l] = preset_mo[l] = true;
            grey[l] = cal == 1;
        }
        memcpy(saved[l], preset[l].g, sizeof(saved[l]));
    }
    fclose(f);
    for (int l = 0; l < LK_KINDS; l++)
        logmsg("wb: %s preset %s r %u b %u%s", light_kind_name(l), have[l] ? "read" : "none", preset[l].g[0],
               preset[l].g[3], grey[l] ? ", calibrated" : "");
}

void wb_kind(int k)
{
    if (k < 0 || k >= LK_KINDS)
        return;
    bool first = !named;                        /* the first naming applies its preset even when it is the start's kind */
    named = true;
    if (k == cur && !first)
        return;
    logmsg("wb: %s -> %s: preset %s (gains r %u b %u); the AWB's last r/b cam0 %u/%u (%u rounds) cam1 %u/%u (%u rounds)",
           light_kind_name(cur), light_kind_name(k), have[k] ? "kept" : "none: learning", preset[k].g[0],
           preset[k].g[3], last[0].g[0], last[0].g[3], calls[0], last[1].g[0], last[1].g[3], calls[1]);
    for (int c = 0; c < CAMS; c++) {
        calls[c] = 0;
        settled[c] = false;
    }
    cur = k;
    for (int c = 0; c < CAMS; c++)              /* at once: a shot is over before the AWB's first round */
        if (handle[c] && have[k]) {
            __real_CamerIcIspWbSetGains(handle[c], preset[k].g);
            if (preset_mo[k]) {
                __real_CamerIcIspSetCrossTalkCoefficients(handle[c], preset[k].m);
                __real_CamerIcIspSetCrossTalkOffset(handle[c], preset[k].o);
            }
        }
}

void wb_gains(int k, unsigned *r, unsigned *b)
{
    const uint16_t *g = k >= 0 && k < LK_KINDS && have[k] ? preset[k].g : last[0].g;
    *r = g[0];
    *b = g[3];
}

void wb_now(unsigned *r, unsigned *b)
{
    wb_gains(cur, r, b);
}

void wb_table(uint16_t gains[LK_KINDS][2], bool known[LK_KINDS])
{
    for (int k = 0; k < LK_KINDS; k++) {
        gains[k][0] = preset[k].g[0];
        gains[k][1] = preset[k].g[3];
        known[k] = have[k];
    }
}

bool wb_known(void)
{
    return have[cur];
}

void wb_keep(void)
{
    if (!dirty)
        return;
    dirty = false;
    FILE *f = fopen(WB_FILE, "w");
    if (!f)
        return;
    for (int l = 0; l < LK_KINDS; l++) {
        const uint16_t *v = preset[l].g;
        for (int i = 0; i < NG + NM + NO; i++)
            fprintf(f, "%u ", have[l] && (i < NG || preset_mo[l]) ? v[i] : 0);
        fprintf(f, "%u\n", have[l] && grey[l] ? 1 : 0);
        memcpy(saved[l], preset[l].g, sizeof(saved[l]));
    }
    fclose(f);
    for (int l = 0; l < LK_KINDS; l++)
        if (have[l])
            logmsg("wb: kept %s r %u b %u%s", light_kind_name(l), preset[l].g[0], preset[l].g[3],
                   grey[l] ? ", calibrated" : "");
}
