/*
 * test156, on this machine: firmware/k230_app/common/flicker.c on made frames whose light is known. A scene with strong row
 * structure (a lattice of diagonal bars, a gradient, the sensor's noise) lit by: nothing that flickers, a 100 Hz mains
 * lamp, the same in the ISP's 320x240 channel, 120 Hz at 15 fps (bands standing still: not seen, documented) and at
 * another frame time, a PWM-dimmed LED lamp, a lamp on the left half with steady light on the right, the exposure
 * changing between the frames, a dark room, a noisy picture at high gain.
 *   flicker_host     prints CHECK pass|FAIL <name>: <detail>
 */
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "flicker.h"

#define FULL_W 2592
#define FULL_H 1944
#define ROW_US 32.5f                    /* the OV5647's row time in the 2592x1944 mode */
#define FRAME_S (1.0 / 15.0)
static const double PI = 3.14159265358979323846;
static int fails;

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

static uint32_t rnd = 12345;
static double noise(void)                     /* about +-1 */
{
    double s = 0;
    for (int i = 0; i < 4; i++) {
        rnd = rnd * 1103515245u + 12345u;
        s += (double)((rnd >> 8) & 0xffff) / 65535.0 - 0.5;
    }
    return s;
}

/* the scene: a gradient and diagonal bars (strong row structure), brightness ~level */
static double scene(unsigned x, unsigned y, unsigned w, unsigned h, double level)
{
    double g = 0.8 + 0.4 * (double)x / w + 0.2 * (double)y / h;
    unsigned d = (x * 7 + y * 3) % 211;
    return level * g * (d < 23 ? 1.35 : 1.0);
}

struct light {
    double hz, depth;       /* the flicker (0: steady) */
    int left_only;          /* the flickering light on the left half only, the right steady */
    double gain2;           /* the second frame's exposure / the first's (an exposure step between them) */
    double noise_sd;
    double level;
    double dt;              /* the time between the two frames */
};

static void make(uint8_t *y, unsigned w, unsigned h, double row_us, double t0, double expo, const struct light *l)
{
    for (unsigned r = 0; r < h; r++) {
        double t = t0 + r * row_us * 1e-6;
        double fl = l->hz > 0 ? 1.0 + l->depth * sin(2 * PI * l->hz * t) : 1.0;
        for (unsigned x = 0; x < w; x++) {
            double f = l->left_only && x >= w / 2 ? 1.0 : fl;
            double v = scene(x * (FULL_W / w), r * (FULL_H / h), FULL_W, FULL_H, l->level) * f * expo +
                       noise() * l->noise_sd;
            y[r * w + x] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v + 0.5);
        }
    }
}

static int run(const struct light *l, unsigned w, unsigned h, struct flicker *f)
{
    uint8_t *a = malloc(w * h), *b = malloc(w * h);
    double row_us = ROW_US * (double)FULL_H / h;
    make(a, w, h, row_us, 0.0123, 1.0, l);
    make(b, w, h, row_us, 0.0123 + l->dt, l->gain2 > 0 ? l->gain2 : 1.0, l);
    int rc = flicker_measure(a, b, w, h, w, (float)row_us, f);
    free(a);
    free(b);
    return rc;
}

static int near(double v, double want, double tol) { return fabs(v - want) <= tol; }

int main(void)
{
    struct flicker f;
    struct light steady = { 0, 0, 0, 1, 1.0, 100, FRAME_S };
    int rc = run(&steady, FULL_W, FULL_H, &f);
    check("steady light, a scene full of row structure: no flicker", rc == 0 && f.hz == 0, "rc %d, %.1f Hz %.2f %%",
          rc, f.hz, f.strength);

    struct light lamp = { 100, 0.20, 0, 1, 1.0, 100, FRAME_S };
    rc = run(&lamp, FULL_W, FULL_H, &f);
    check("a 100 Hz mains lamp (20 % deep), full size: 100 Hz", rc == 0 && near(f.hz, 100, 3) && f.strength > 5,
          "%.1f Hz %.2f %%", f.hz, f.strength);
    float full = f.strength;

    rc = run(&lamp, 320, 240, &f);
    check("the same in the ISP's 320x240 channel: 100 Hz", rc == 0 && near(f.hz, 100, 4) && f.strength > 5,
          "%.1f Hz %.2f %% (full size %.2f %%)", f.hz, f.strength, full);

    struct light us = { 120, 0.20, 0, 1, 1.0, 100, FRAME_S };
    rc = run(&us, FULL_W, FULL_H, &f);
    check("120 Hz at 15 fps: 8 cycles a frame, the bands stand still: not seen (documented, open)",
          rc == 0 && f.hz == 0, "%.1f Hz %.2f %%", f.hz, f.strength);
    us.dt = 0.06825;                            /* a frame of 2100 lines */
    rc = run(&us, FULL_W, FULL_H, &f);
    check("120 Hz with frames 68.25 ms apart: 120 Hz", rc == 0 && near(f.hz, 120, 3), "%.1f Hz %.2f %%", f.hz,
          f.strength);

    struct light pwm = { 2000, 0.30, 0, 1, 1.0, 100, FRAME_S + 0.00011 };
    rc = run(&pwm, FULL_W, FULL_H, &f);
    check("an LED lamp dimmed by 2 kHz PWM, full size: 2 kHz", rc == 0 && near(f.hz, 2000, 60), "%.0f Hz %.2f %%",
          f.hz, f.strength);

    struct light half = { 100, 0.20, 1, 1, 1.0, 100, FRAME_S };
    rc = run(&half, FULL_W, FULL_H, &f);
    float lmin = 1e9f, rmax = 0;
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            if (c < FLK_GW / 2 && f.block[r][c] < lmin)
                lmin = f.block[r][c];
            if (c >= FLK_GW / 2 && f.block[r][c] > rmax)
                rmax = f.block[r][c];
        }
    check("a lamp on the left half, steady light on the right: the left blocks flicker, the right not",
          rc == 0 && near(f.hz, 100, 3) && lmin > 4 * FLK_MIN && rmax < 1.0f, "%.1f Hz, left at least %.2f %%, right at "
          "most %.2f %%", f.hz, lmin, rmax);

    struct light step = { 0, 0, 0, 1.08, 1.0, 100, FRAME_S };
    rc = run(&step, FULL_W, FULL_H, &f);
    check("the exposure 8 % up between the frames, steady light: no flicker", rc == 0 && f.hz == 0, "%.1f Hz %.2f %%",
          f.hz, f.strength);

    struct light dark = { 100, 0.20, 0, 1, 1.0, 3, FRAME_S };
    rc = run(&dark, FULL_W, FULL_H, &f);
    check("a dark room (mean ~3): too dark to tell", rc == -1, "rc %d, mean %u", rc, f.mean);

    struct light grain = { 0, 0, 0, 1, 4.0, 60, FRAME_S };
    rc = run(&grain, FULL_W, FULL_H, &f);
    check("high gain noise (sd 4 of 60), steady: no flicker", rc == 0 && f.hz == 0, "%.1f Hz %.2f %%", f.hz,
          f.strength);
    rc = run(&grain, 320, 240, &f);
    check("the same at 320x240: no flicker", rc == 0 && f.hz == 0, "%.1f Hz %.2f %%", f.hz, f.strength);

    struct light weak = { 100, 0.03, 0, 1, 1.0, 100, FRAME_S };
    rc = run(&weak, 320, 240, &f);
    check("a weak 100 Hz (3 %, a halogen) at 320x240: 100 Hz", rc == 0 && near(f.hz, 100, 4), "%.1f Hz %.2f %%", f.hz,
          f.strength);
    return fails ? 1 : 0;
}
