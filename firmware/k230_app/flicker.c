/*
 * The room's light flicker from two frames in a row (flicker.h; DESIGN.md 5.3.21 "Flicker"; tests/test156).
 *
 * Each row's mean brightness per block column (every 4th pixel), the two frames' ratio per row minus 1: the scene is
 * the same in both and cancels, a flicker's bands move between the frames and stay. That ratio, with a straight line
 * fitted out (a change of exposure or light between the frames is uniform; vignetting cancels), Hann-windowed, its
 * amplitude scanned over the band frequencies: 1 Hz steps from 40 to 400 Hz (mains), then 1 % steps to 90 % of the
 * rows' Nyquist (PWM-dimmed LED lamps). The strongest peak is a flicker when it is at least FLK_MIN % and 4x the scan's
 * median; then each block's amplitude at it (its rows, its columns).
 */
#include "flicker.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#define STEP_X   4
#define MAX_ROWS 2048
#define PEAK_X   4.0f        /* the peak over the scan's median: a band, not the ratio's noise */

static const double TAU = 6.28318530717958647692;

/* the amplitude (% of 1) of r[0..n) at hz: Hann window, a straight line fitted out first */
static float amplitude(const float *r, unsigned n, double hz, double row_s)
{
    if (n < 8)
        return 0;
    double sw = 0, sx = 0, sy = 0, sxx = 0, sxy = 0;
    for (unsigned i = 0; i < n; i++) {
        sx += i;
        sy += r[i];
        sxx += (double)i * i;
        sxy += (double)i * r[i];
    }
    double den = n * sxx - sx * sx, k = den ? (n * sxy - sx * sy) / den : 0, c = (sy - k * sx) / n;
    double w = TAU * hz * row_s, re = 0, im = 0;
    double cr = 1, ci = 0, dr = cos(w), di = -sin(w);       /* e^{-j w i} by rotation */
    for (unsigned i = 0; i < n; i++) {
        double win = 0.5 - 0.5 * cos(TAU * i / (n - 1)), v = (r[i] - (k * i + c)) * win;
        re += v * cr;
        im += v * ci;
        sw += win;
        double t = cr * dr - ci * di;
        ci = cr * di + ci * dr;
        cr = t;
    }
    return (float)(200.0 * sqrt(re * re + im * im) / sw);   /* 2|X| / sum(w), in % */
}

static int cmpf(const void *a, const void *b)
{
    float x = *(const float *)a, y = *(const float *)b;
    return x < y ? -1 : x > y;
}

int flicker_measure(const uint8_t *y1, const uint8_t *y2, unsigned w, unsigned h, unsigned stride, float row_us,
                    struct flicker *f)
{
    memset(f, 0, sizeof(*f));
    if (h > MAX_ROWS)
        h = MAX_ROWS;
    if (h < 16 || w < FLK_GW * STEP_X)
        return -1;
    /* the row sums per block column, both frames */
    float (*s1)[FLK_GW] = calloc(h, sizeof(*s1)), (*s2)[FLK_GW] = calloc(h, sizeof(*s2));
    float *r = malloc(h * sizeof(float));
    if (!s1 || !s2 || !r) {
        free(s1);
        free(s2);
        free(r);
        return -1;
    }
    double total = 0;
    unsigned cnt = 0;
    for (unsigned y = 0; y < h; y++) {
        const uint8_t *a = y1 + (size_t)y * stride, *b = y2 + (size_t)y * stride;
        for (unsigned x = 0; x < w; x += STEP_X) {
            unsigned c = x * FLK_GW / w;
            s1[y][c] += a[x];
            s2[y][c] += b[x];
            total += a[x];
            cnt++;
        }
    }
    f->mean = (unsigned)(total / cnt + 0.5);
    int rc = -1;
    if (f->mean >= FLK_DARK) {
        rc = 0;
        double row_s = row_us * 1e-6;
        for (unsigned y = 0; y < h; y++) {          /* the whole frame's ratio */
            float a = 0, b = 0;
            for (int c = 0; c < FLK_GW; c++)
                a += s1[y][c], b += s2[y][c];
            r[y] = a > 0 ? b / a - 1.0f : 0;
        }
        double nyq = 0.9 * 0.5 / row_s;
        float amp[1024];
        double fr[1024];
        unsigned m = 0;
        for (double hz = 40; hz <= nyq && m < 1024; hz = hz < 400 ? hz + 1 : hz * 1.01) {
            fr[m] = hz;
            amp[m++] = amplitude(r, h, hz, row_s);
        }
        unsigned best = 0;
        for (unsigned i = 1; i < m; i++)
            if (amp[i] > amp[best])
                best = i;
        float sorted[1024];
        memcpy(sorted, amp, m * sizeof(float));
        qsort(sorted, m, sizeof(float), cmpf);
        float median = m ? sorted[m / 2] : 0;
        if (m && amp[best] >= FLK_MIN && amp[best] >= PEAK_X * median) {
            f->hz = (float)fr[best];
            f->strength = amp[best];
            for (int br = 0; br < FLK_GH; br++) {    /* each block at that frequency */
                unsigned y0 = br * h / FLK_GH, y1r = (br + 1) * h / FLK_GH;
                for (int c = 0; c < FLK_GW; c++) {
                    for (unsigned y = y0; y < y1r; y++)
                        r[y - y0] = s1[y][c] > 0 ? s2[y][c] / s1[y][c] - 1.0f : 0;
                    f->block[br][c] = amplitude(r, y1r - y0, fr[best], row_s);
                }
            }
        }
    }
    free(s1);
    free(s2);
    free(r);
    return rc;
}
