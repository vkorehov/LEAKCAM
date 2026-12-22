/*
 * test150, on this machine: firmware/k230_app/common/wb.c's logic with the ISP library replaced by stand-ins (the real
 * functions record what a camera was given; the automatic white balance is this program calling the wrappers as
 * libisp does). One preset per light kind (lightmap.h: dark, dim, daylight, warm, cold). What cannot be made on the
 * bench without a hand: the room's light changing colour over minutes, a lamp of each kind.
 *   wb_host 3 : a file whose room presets are each other's light (as the bench's of 2026-12-22)
 *   wb_host 1 : learn, hold, follow, calibrate, keep (writes WB_FILE)      wb_host 2 : a new start reads WB_FILE
 */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "wb.h"

int __wrap_CamerIcIspWbSetGains(void *h, const uint16_t *g);
int __wrap_CamerIcIspSetCrossTalkCoefficients(void *h, const uint16_t *m);
int __wrap_CamerIcIspSetCrossTalkOffset(void *h, const uint16_t *o);

static int cam0, cam1;                          /* the two ISP handles */
static uint16_t got_g[2][4], got_m[2][9], got_o[2][3];
static int fails;

static int idx(void *h) { return h == &cam1; }
int __real_CamerIcIspWbSetGains(void *h, const uint16_t *g) { memcpy(got_g[idx(h)], g, 8); return 0; }
int __real_CamerIcIspSetCrossTalkCoefficients(void *h, const uint16_t *m) { memcpy(got_m[idx(h)], m, 18); return 0; }
int __real_CamerIcIspSetCrossTalkOffset(void *h, const uint16_t *o) { memcpy(got_o[idx(h)], o, 6); return 0; }

void logmsg(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    printf("    log: ");
    vprintf(fmt, ap);
    printf("\n");
    va_end(ap);
}

static void check(const char *name, int ok, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    printf("CHECK %s %s: ", ok ? "pass" : "FAIL", name);
    vprintf(fmt, ap);
    printf("\n");
    va_end(ap);
    fails += !ok;
}

/* one round of the automatic white balance on a camera: matrix, offsets, gains (red, green, green, blue) */
static void awb(void *h, unsigned r, unsigned b, unsigned m0)
{
    uint16_t g[4] = { (uint16_t)r, 1024, 1024, (uint16_t)b }, m[9] = { (uint16_t)m0, 2, 3, 4, 5, 6, 7, 8, 9 }, o[3] = { (uint16_t)m0, 1, 2 };
    __wrap_CamerIcIspSetCrossTalkCoefficients(h, m);
    __wrap_CamerIcIspSetCrossTalkOffset(h, o);
    __wrap_CamerIcIspWbSetGains(h, g);
}

static void both(unsigned r0, unsigned b0, unsigned r1, unsigned b1, unsigned m0, int rounds)
{
    for (int i = 0; i < rounds; i++) {
        awb(&cam0, r0, b0, m0);
        awb(&cam1, r1, b1, m0 + 100);
    }
}

/* a flat NV12 frame of one colour (R, G, B 0-255; BT.601) */
#define FW 64
#define FH 64
static uint8_t fy[FW * FH], fuv[FW * FH / 2];
static void frame(float r, float g, float b)
{
    float y = 0.299f * r + 0.587f * g + 0.114f * b, u = (b - y) / 1.772f, v = (r - y) / 1.402f;
    memset(fy, (int)(y + 0.5f), sizeof(fy));
    for (unsigned i = 0; i < sizeof(fuv); i += 2) {
        fuv[i] = (uint8_t)(128 + (int)(u < 0 ? u - 0.5f : u + 0.5f));
        fuv[i + 1] = (uint8_t)(128 + (int)(v < 0 ? v - 0.5f : v + 0.5f));
    }
}

#define R(c) got_g[c][0]
#define B(c) got_g[c][3]
/* the two cameras' gains the same: within 1 count of 1024 (the room's preset moves by fractions between their rounds) */
#define SAME() (abs((int)R(0) - (int)R(1)) <= 1 && abs((int)B(0) - (int)B(1)) <= 1)

int main(int argc, char **argv)
{
    int phase = argc > 1 ? atoi(argv[1]) : 1;
    if (phase == 3) {
        FILE *w = fopen(WB_FILE, "w");
        if (!w)
            return 2;
        static const unsigned kept[LK_KINDS][2] = { { 1955, 1397 }, { 1840, 1668 }, { 1044, 2448 }, { 1354, 1847 }, { 0, 0 } };
        for (int k = 0; k < LK_KINDS; k++)
            fprintf(w, "%u %u %u %u 1 2 3 4 5 6 7 8 9 1 2 3 %d\n", kept[k][0], kept[k][0] ? 1024 : 0, 1024, kept[k][1], k < 2);
        fclose(w);
        wb_load();
        uint16_t t[LK_KINDS][2];
        bool kn[LK_KINDS];
        wb_table(t, kn);
        check("daylight kept with a lamp's gains, warm with daylight's: both dropped, the LEDs' kept", kn[LK_DARK] &&
              kn[LK_DIM] && !kn[LK_DAYLIGHT] && !kn[LK_WARM], "%d%d%d%d", kn[0], kn[1], kn[2], kn[3]);
        both(1500, 1500, 1500, 1500, 10, 1);        /* the cameras open */
        wb_kind(LK_DAYLIGHT);
        both(1049, 2408, 1040, 2491, 10, 20);
        check("named daylight, a lamp since switched on: nothing learnt", !wb_known(), "");
        both(1490, 1483, 1490, 1483, 10, 6);
        check("daylight again: learnt", wb_known() && R(0) == 1490 && B(0) == 1483, "r %u b %u", R(0), B(0));
        both(1049, 2408, 1040, 2491, 10, 3000);
        check("an evening of lamp light under the name daylight: its preset stays", R(0) == 1490 && B(0) == 1483, "r %u b %u",
              R(0), B(0));
        wb_kind(LK_WARM);
        both(1044, 2448, 1044, 2448, 10, 6);
        check("the lamp named warm: learnt", wb_known() && R(0) == 1044 && B(0) == 2448, "r %u b %u", R(0), B(0));
        both(1490, 1483, 1490, 1483, 10, 3000);
        check("a day of daylight under the name warm: its preset stays", R(0) == 1044 && B(0) == 2448, "r %u b %u", R(0), B(0));
        return fails != 0;
    }
    wb_load();
    if (phase == 2) {                           /* a new start: both presets from the file, from the first round */
        check("new start: the room's preset known before any frame", wb_known(), "");
        both(900, 2500, 2600, 800, 50, 1);
        check("new start, room light: the first round of both cameras gets the kept preset, not the automatic's",
              SAME() && R(0) >= 1900 && R(0) <= 1920 && B(0) >= 1495 && B(0) <= 1510, "cam0 r %u b %u, cam1 r %u b %u", R(0), B(0), R(1), B(1));
        unsigned room_r = R(0), dark_r = 0, dark_b = 0;
        FILE *f = fopen(WB_FILE, "r");          /* the dark line (the first): its gains as kept */
        if (f) {
            unsigned g2;
            if (fscanf(f, "%u %u %u", &dark_r, &g2, &g2) != 3 || fscanf(f, "%u", &dark_b) != 1)
                dark_r = dark_b = 0;
            fclose(f);
        }
        wb_kind(LK_DARK);
        check("new start, LEDs on: the LEDs' preset on both cameras at once (before the automatic's next round)",
              R(0) == dark_r && B(0) == dark_b && R(1) == dark_r && B(1) == dark_b && got_m[0][0] == 70 && got_m[1][0] == 70,
              "cam0 r %u b %u matrix %u, cam1 r %u b %u matrix %u (kept r %u b %u)", R(0), B(0), got_m[0][0], R(1), B(1),
              got_m[1][0], dark_r, dark_b);
        check("new start: the LEDs' preset known", wb_known(), "");
        check("new start: the dark preset read as calibrated (grey flag 1): no calibration", !wb_calibrating(), "");
        wb_kind(LK_DIM);
        check("new start: the dim kind has no preset (only dark was lit)", !wb_known(), "");
        wb_kind(LK_WARM);
        check("new start: the warm lamp's preset known", wb_known(), "");
        wb_kind(LK_DAYLIGHT);
        check("new start, LEDs off: the room's preset back at once", abs((int)R(0) - (int)room_r) <= 1 && SAME(), "r %u %u", R(0), R(1));
        return fails != 0;
    }

    /* 1. no presets: the automatic runs, the cameras differ (each judges its own scene) */
    check("no file: no preset known", !wb_known(), "");
    both(1500, 1900, 1700, 1700, 10, 1);
    check("no preset, room light: each camera gets the automatic's own gains", R(0) == 1500 && R(1) == 1700, "r %u %u", R(0), R(1));
    /* 2. before a probe named the light nothing is learnt (the start's frames taught "daylight" a lamp's gains,
     * test150 2026-11-19) */
    both(1500, 1900, 1700, 1700, 10, 6);
    check("steady but no kind named yet (no probe): nothing learnt", !wb_known(), "");
    wb_kind(LK_DAYLIGHT);                       /* the job's probe names the room's light */
    /* 2b. unsteady gains teach nothing */
    for (int i = 0; i < 12; i++)
        both(1500 + 40 * (i & 1), 1900, 1700 - 40 * (i & 1), 1700, 10, 1);
    check("gains that keep moving (4 %): no preset learnt", !wb_known(), "");
    /* 3. steady: learnt, the mean of both, the same on both from the next round */
    both(1500, 1900, 1700, 1700, 10, 6);
    check("steady for 4 rounds on both cameras: the room's preset learnt", wb_known(), "");
    both(1500, 1900, 1700, 1700, 10, 1);
    check("the room's preset: both cameras the same, the mean of the two (red 1600, blue 1800), the first camera's matrix",
          SAME() && R(0) >= 1598 && R(0) <= 1602 && B(0) >= 1798 && B(0) <= 1802 && got_m[1][0] == 10 && got_o[1][0] == 10,
          "cam0 r %u b %u, cam1 r %u b %u, cam1 matrix %u", R(0), B(0), R(1), B(1), got_m[1][0]);
    /* 4. the LEDs: their own preset, learnt apart */
    wb_kind(LK_DARK);
    check("LEDs on, no LED preset yet: not known (the caller gives the automatic frames)", !wb_known(), "");
    both(1200, 2100, 1300, 2000, 70, 1);
    check("LEDs on, no preset: the automatic's own gains", R(0) == 1200 && R(1) == 1300, "r %u %u", R(0), R(1));
    both(1200, 2100, 1300, 2000, 70, 5);
    check("LEDs steady: the LEDs' preset learnt (red 1250, blue 2050), both cameras the same",
          wb_known() && R(0) == 1250 && R(1) == 1250 && B(0) == 2050 && B(1) == 2050, "cam0 r %u b %u, cam1 r %u b %u", R(0), B(0), R(1), B(1));
    /* 5. the LEDs' preset is fixed: whatever the automatic says from now on */
    both(900, 2600, 2400, 900, 99, 3000);
    check("LEDs: 3000 rounds of other gains from the automatic: the preset unchanged, its own matrix",
          R(0) == 1250 && R(1) == 1250 && B(0) == 2050 && B(1) == 2050 && got_m[0][0] == 70 && got_m[1][0] == 70,
          "cam0 r %u b %u matrix %u", R(0), B(0), got_m[0][0]);
    /* 6. back to the room: its preset at once, not the LEDs' and not the automatic's */
    wb_kind(LK_DAYLIGHT);
    check("LEDs off: the room's preset on both cameras at once", SAME() && R(0) >= 1598 && R(0) <= 1602 && got_m[0][0] == 10,
          "r %u %u matrix %u", R(0), R(1), got_m[0][0]);
    wb_keep();
    /* 7. the room's light changes (daylight to lamps: red +20 %): followed very slowly */
    unsigned r0 = R(0), target = 1920;
    both(target, 1500, target, 1500, 10, 1);
    both(target, 1500, target, 1500, 10, 4);
    check("room light changed: after 5 rounds (a shot) the preset moved less than 1 %", R(0) - r0 <= 16 && SAME(), "red %u -> %u of %u", r0, R(0), target);
    both(target, 1500, target, 1500, 10, 250);
    unsigned mid = R(0);
    check("... after 255 rounds (~1 min of live video, both cameras): 55-70 % of the way",
          (mid - r0) * 100 >= (target - r0) * 55 && (mid - r0) * 100 <= (target - r0) * 70, "red %u (%u %%)", mid, (mid - r0) * 100 / (target - r0));
    both(target, 1500, target, 1500, 10, 1500);
    check("... after 1755 rounds: there (within 1 %), both cameras the same", target - R(0) <= 19 && SAME(), "red %u of %u", R(0), target);
    /* 8. the LEDs' preset did not move with the room's */
    wb_kind(LK_DARK);
    check("LEDs on again: still the LEDs' preset", R(0) == 1250 && B(0) == 2050 && R(1) == 1250, "r %u b %u", R(0), B(0));

    /* 9. the dark preset calibrated to grey by the lit pictures (wb_measure), each step on both cameras at once */
    unsigned seen[3];
    check("a learnt LED preset is not grey yet: calibrating", wb_calibrating(), "");
    wb_moved();
    int steps = 0;
    unsigned r_prev = R(0), b_prev = B(0);
    for (; steps < 12 && wb_calibrating(); steps++) {
        /* the scene: a grey ceiling seen through the gains; the colour answers the gains' change (cyan at 1250/2050:
         * red low, blue high), modelled as R ~ r / 1600, B ~ 2050 / b ... grey at r 1600, b 1640 */
        float rr = (float)R(0) / 1600.0f, bb = (float)B(0) / 1640.0f;
        float Rv = 120 * rr, Gv = 120, Bv = 120 * bb;
        frame(Rv, Gv, Bv);
        wb_measure(fy, fuv, FW, FH, FW, seen);
        if (steps == 0)
            check("a cyan lit frame: the gains moved (red up, blue down), on both cameras at once, wb_moved set",
                  wb_moved() && R(0) > r_prev && B(0) < b_prev && SAME(), "r %u -> %u, b %u -> %u, seen %u/%u/%u", r_prev,
                  R(0), b_prev, B(0), seen[0], seen[1], seen[2]);
    }
    check("calibrated to grey within 8 frames (the job's WB_CAL_ROUNDS) at a 1:1 colour answer", !wb_calibrating() && steps <= 8,
          "%d frames, r %u b %u", steps, R(0), B(0));
    unsigned cal_r = R(0);
    wb_moved();                                 /* cleared: the last step's */
    frame(120, 120, 120);
    wb_measure(fy, fuv, FW, FH, FW, seen);
    check("grey: the gains stay, wb_moved not set", R(0) == cal_r && !wb_moved(), "r %u", R(0));
    check("the frame's colour as seen (R, G, B within 2 of 120)", abs((int)seen[0] - 120) <= 2 && abs((int)seen[1] - 120) <= 2 &&
          abs((int)seen[2] - 120) <= 2, "%u/%u/%u", seen[0], seen[1], seen[2]);

    /* 10. the room's kinds are not judged by the pictures (the room's light is not grey) */
    wb_kind(LK_DAYLIGHT);
    unsigned day_r = R(0);
    frame(60, 120, 180);
    wb_measure(fy, fuv, FW, FH, FW, seen);
    check("daylight: a coloured frame moves nothing, not measured", R(0) == day_r && !seen[1] && !wb_calibrating(), "r %u", R(0));

    /* 11. the kinds apart: a warm lamp learns its own preset, daylight's stays */
    wb_kind(LK_WARM);
    check("warm lamp, no preset yet: not known", !wb_known(), "");
    both(1000, 2600, 1000, 2600, 30, 6);
    check("warm lamp steady: its own preset learnt (red 1000, blue 2600)", wb_known() && R(0) == 1000 && B(0) == 2600,
          "r %u b %u", R(0), B(0));
    wb_kind(LK_DAYLIGHT);
    check("back to daylight: its preset at once", abs((int)R(0) - (int)day_r) <= 1 && SAME(), "r %u (was %u)", R(0), day_r);
    uint16_t tab[LK_KINDS][2];
    bool known[LK_KINDS];
    wb_table(tab, known);
    check("the table: dark, daylight, warm known; dim, cold not", known[LK_DARK] && known[LK_DAYLIGHT] && known[LK_WARM] &&
          !known[LK_DIM] && !known[LK_COLD] && tab[LK_WARM][0] == 1000 && tab[LK_DARK][0] == cal_r, "warm r %u dark r %u",
          tab[LK_WARM][0], tab[LK_DARK][0]);
    unsigned r, b;
    wb_gains(LK_WARM, &r, &b);
    check("wb_gains(warm): the warm preset's", r == 1000 && b == 2600, "r %u b %u", r, b);
    wb_keep();                                  /* the room's moved by more than 3 %: written again */
    FILE *f = fopen(WB_FILE, "r");
    int lines = 0, ch;
    while (f && (ch = fgetc(f)) != EOF)
        lines += ch == '\n';
    if (f)
        fclose(f);
    check("the file: one line per kind (5)", lines == LK_KINDS, "%d lines", lines);
    /* after the file (phase 2 wants dim without a preset): our LEDs mixed with a lamp, the automatic never steady in
     * the learning frames (test150 2026-11-19: nothing kept, the next video without a preset) */
    wb_kind(LK_DIM);
    for (int i = 0; i < 14; i++)
        both(1200 + 60 * (i & 1), 2000, 1260 - 60 * (i & 1), 2000, 70, 1);
    check("dim, the automatic never steady: no preset learnt", !wb_known(), "");
    check("... taken from its last gains (wb_take), not grey: calibrated next", wb_take() && wb_known() && wb_calibrating(),
          "r %u", R(0));
    check("... a room kind is never taken unsettled", (wb_kind(LK_COLD), !wb_take() && !wb_known()), "");
    return fails != 0;
}
