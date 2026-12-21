/*
 * test159, on this machine: firmware/k230_app/common/stack.c, the shot's frame as the running mean of k frames (DESIGN.md
 * 5.3.21 "Several short frames"): exact rounding for every sum, identical frames unchanged, the grain down by ~sqrt(k),
 * the running mean within a level of the true mean, k out of range ignored.
 *   gcc -Wall -Wextra -O1 -I firmware/k230_app/common -o stack_host tests/test159-frame-stacking/host/stack_host.c \
 *       firmware/k230_app/common/stack.c -lm && ./stack_host       prints CHECK pass|FAIL <name>: <detail>
 */
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "stack.h"

#define N 200000

static int fails, checks;

static void check(const char *name, int ok, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    printf("CHECK %s %s: ", ok ? "pass" : "FAIL", name);
    vprintf(fmt, ap);
    printf("\n");
    va_end(ap);
    checks++;
    fails += !ok;
}

static double gauss(void)       /* Box-Muller, fixed seed: the same numbers every run */
{
    double u = (rand() + 1.0) / (RAND_MAX + 2.0), v = (rand() + 1.0) / (RAND_MAX + 2.0);
    return sqrt(-2 * log(u)) * cos(2 * M_PI * v);
}

static void noisy(unsigned char *f, double level, double sigma)
{
    for (int i = 0; i < N; i++) {
        double x = level + sigma * gauss();
        f[i] = (unsigned char)(x < 0 ? 0 : x > 255 ? 255 : lround(x));
    }
}

static double stdev(const unsigned char *f)
{
    double s = 0, q = 0;
    for (int i = 0; i < N; i++)
        s += f[i], q += (double)f[i] * f[i];
    s /= N;
    return sqrt(q / N - s * s);
}

int main(void)
{
    static unsigned char a[N], b[N], frames[STACK_MAX][N];
    srand(159);
    /* 1. every (mean so far, new value, k): the multiply equals the division, rounded to the nearest (byte 0: an exact
     *    half up; byte 2: down) */
    long bad = 0;
    for (unsigned k = 2; k <= STACK_MAX; k++)
        for (unsigned m = 0; m < 256; m++)
            for (unsigned x = 0; x < 256; x++) {
                unsigned char acc[3] = { (unsigned char)m, (unsigned char)m, (unsigned char)m };
                unsigned char xx[3] = { (unsigned char)x, (unsigned char)x, (unsigned char)x };
                stack_add(acc, xx, 3, k);
                bad += acc[0] != (m * (k - 1) + x + k / 2) / k;
                bad += acc[2] != (m * (k - 1) + x + (k - 1) / 2) / k;
            }
    check("exact rounding", bad == 0, "%ld of %u sums off", bad, (STACK_MAX - 1) * 65536 * 2);
    /* 2. k identical frames: the frame itself */
    noisy(a, 120, 30);
    memcpy(b, a, N);
    for (unsigned k = 2; k <= STACK_MAX; k++)
        stack_add(b, a, N, k);
    check("identical frames unchanged", !memcmp(a, b, N), "8 copies of one frame");
    /* 3. the grain: sigma 8 at level 100 (the sweep's room light at gain 8 looked like this), down by ~sqrt(k);
     *    the rounding adds at most ~0.3 a step */
    for (unsigned i = 0; i < STACK_MAX; i++)
        noisy(frames[i], 100, 8);
    for (unsigned k = 2; k <= STACK_MAX; k *= 2) {
        memcpy(a, frames[0], N);
        for (unsigned f = 2; f <= k; f++)
            stack_add(a, frames[f - 1], N, f);
        double s = stdev(a), want = 8 / sqrt(k);
        check("grain", s <= want * 1.1 + 0.3 && s >= want * 0.8, "k %u: sigma %.2f (8 / sqrt(k) = %.2f)", k, s, want);
    }
    /* 4. the running mean against the exact mean of the 8 frames: each step's rounding (at most 0.5) weighs j / 8 in
     *    the end, so at most 0.5 x (2 + ... + 8) / 8 = 2.2 levels; unbiased on average */
    memcpy(a, frames[0], N);
    for (unsigned f = 2; f <= STACK_MAX; f++)
        stack_add(a, frames[f - 1], N, f);
    int worst = 0;
    double bias = 0;
    for (int i = 0; i < N; i++) {
        double m = 0;
        for (unsigned f = 0; f < STACK_MAX; f++)
            m += frames[f][i];
        m /= STACK_MAX;
        double d = a[i] - m;
        bias += d;
        if (fabs(d) > worst)
            worst = (int)ceil(fabs(d) - 1e-9);
    }
    bias /= N;
    check("running mean", worst <= 2 && fabs(bias) < 0.05, "worst %d level(s) off the exact mean, bias %.3f", worst,
          bias);
    /* 5. k out of range: nothing changes */
    memcpy(b, frames[0], N);
    stack_add(b, frames[1], N, 1);
    stack_add(b, frames[1], N, STACK_MAX + 1);
    /* 6. NV12's UV plane (U on even bytes, V on odd): neither biased */
    memcpy(a, frames[0], N);
    for (unsigned f = 2; f <= STACK_MAX; f++)
        stack_add(a, frames[f - 1], N, f);
    double bu = 0, bv = 0;
    for (int i = 0; i < N; i++) {
        double m = 0;
        for (unsigned f = 0; f < STACK_MAX; f++)
            m += frames[f][i];
        *(i & 1 ? &bv : &bu) += a[i] - m / STACK_MAX;
    }
    bu /= N / 2, bv /= N / 2;
    check("U and V unbiased", fabs(bu) < 0.05 && fabs(bv) < 0.05, "bias U %.3f, V %.3f", bu, bv);
    check("k out of range ignored", !memcmp(b, frames[0], N), "k 1 and %u", STACK_MAX + 1);
    printf("%d/%d checks pass\n", checks - fails, checks);
    return fails != 0;
}
