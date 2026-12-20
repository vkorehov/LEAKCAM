/* Contrast autofocus: see af.h */
#include "af.h"

#include <math.h>
#include <stdlib.h>

#include "job.h"

#define AF_CODES 136            /* lens positions of one sweep: 128 at the finest step (8) and the fine pass's 6 */
#define AF_TILES 96             /* focus.h's grid at 2592x1936 has 70 */
#define AF_KEEP  0.9f           /* of a tile's best score: as sharp to the eye */
#define AF_FLAT  1.5f           /* best / lowest over the sweep under this: nothing there to focus on */
#define AF_SAME  0.98f           /* of the best position's sum: as good, the lower code taken */
#define AF_MIN   1.0f           /* and a best score under this: grain, not detail */

/* a >= f x b, a tie counted as reached. The scores are tenths (af_add), so a tie is common (4.5 against 0.9 x 5.0) and
 * float and the host twin's double rounded it differently; the next value down is 0.01 away (2026-12-20,
 * tests/test163: the board chose 464 where the host rule, on the logged scores, chose 432) */
static int at_least(float a, float f, float b)
{
    return a + 1e-3f >= f * b;
}

static unsigned codes[JOB_CAMS][AF_CODES], ncodes[JOB_CAMS];
static float score[JOB_CAMS][AF_CODES][AF_TILES];   /* < 0: not scored */

void af_reset(void)
{
    for (unsigned s = 0; s < JOB_CAMS; s++)
        ncodes[s] = 0;
}

void af_add(unsigned slot, unsigned code, unsigned tile, float v)
{
    if (slot >= JOB_CAMS || tile >= AF_TILES)
        return;
    v = roundf(v * 10) / 10;                    /* as logged (job.c af_frame): the host twin decides on the same numbers */
    unsigned i = 0;
    while (i < ncodes[slot] && codes[slot][i] != code)
        i++;
    if (i == ncodes[slot]) {
        if (i == AF_CODES)
            return;
        codes[slot][i] = code;
        for (unsigned t = 0; t < AF_TILES; t++)
            score[slot][i][t] = -1;
        ncodes[slot]++;
    }
    score[slot][i][tile] = v;
}

int af_pick(unsigned slot, unsigned *code, unsigned *sharp, unsigned *detail)
{
    if (slot >= JOB_CAMS)
        return -1;
    unsigned n = ncodes[slot], with = 0, served[AF_CODES] = { 0 };
    float sum[AF_CODES] = { 0 };
    for (unsigned t = 0; t < AF_TILES; t++) {
        float top = -1, low = -1;
        for (unsigned i = 0; i < n; i++) {
            float v = score[slot][i][t];
            if (v < 0)
                continue;
            top = v > top ? v : top;
            low = low < 0 || v < low ? v : low;
        }
        if (top < AF_MIN || !at_least(top, AF_FLAT, low))
            continue;
        with++;
        for (unsigned i = 0; i < n; i++) {
            float v = score[slot][i][t];
            if (v < 0)
                continue;
            sum[i] += v / top;
            served[i] += at_least(v, AF_KEEP, top);
        }
    }
    if (!with)
        return -1;
    unsigned best = 0;
    for (unsigned i = 1; i < n; i++)
        if (served[i] > served[best] || (served[i] == served[best] && sum[i] > sum[best]))
            best = i;
    /* of the positions as good as that one (the same tiles sharp, the sum within AF_SAME), the lowest code: a lens
     * that does not leave its rest below some current scores the same there at every code, grain alone chose among
     * them (cam0 2026-12-20: 128, 192, 320 in three sweeps of one view), and the least current holds it */
    for (unsigned i = 0; i < n; i++)
        if (served[i] == served[best] && sum[i] >= AF_SAME * sum[best] && codes[slot][i] < codes[slot][best])
            best = i;
    *code = codes[slot][best];
    *sharp = served[best];
    *detail = with;
    return 0;
}

static int by_float(const void *a, const void *b)
{
    float x = *(const float *)a, y = *(const float *)b;
    return (x > y) - (x < y);
}

unsigned af_stack(unsigned slot, unsigned *out, unsigned most)
{
    if (slot >= JOB_CAMS || !ncodes[slot] || !most)
        return 0;
    unsigned n = ncodes[slot], rest = 0, with = 0, count = 1;
    static float top[AF_TILES];                 /* a tile's best score; < 0: no detail there */
    static unsigned char need[AF_TILES];
    for (unsigned i = 1; i < n; i++)
        if (codes[slot][i] < codes[slot][rest])
            rest = i;
    for (unsigned t = 0; t < AF_TILES; t++) {
        float hi = -1, low = -1;
        for (unsigned i = 0; i < n; i++) {
            float v = score[slot][i][t];
            if (v < 0)
                continue;
            hi = v > hi ? v : hi;
            low = low < 0 || v < low ? v : low;
        }
        need[t] = hi >= AF_MIN && at_least(hi, AF_FLAT, low);
        top[t] = need[t] ? hi : -1;
        with += need[t];
    }
    out[0] = codes[slot][rest];
    /* the codes at which the lens is still at rest: upwards from the lowest, while the tiles sharp at rest keep their
     * score */
    unsigned char idle[AF_CODES] = { 0 };
    idle[rest] = 1;
    for (unsigned last = codes[slot][rest];;) {
        unsigned next = n;
        for (unsigned i = 0; i < n; i++)
            if (codes[slot][i] > last && (next == n || codes[slot][i] < codes[slot][next]))
                next = i;
        if (next == n)
            break;
        static float ratio[AF_TILES];
        unsigned k = 0;
        for (unsigned t = 0; t < AF_TILES; t++)
            if (need[t] && at_least(score[slot][rest][t], AF_KEEP, top[t]) && score[slot][next][t] >= 0)
                ratio[k++] = score[slot][next][t] / (score[slot][rest][t] > 1e-6f ? score[slot][rest][t] : 1e-6f);
        if (k < 3)
            break;
        qsort(ratio, k, sizeof(ratio[0]), by_float);
        if (ratio[k / 2] < 0.9f || ratio[k / 2] > 1.1f)
            break;
        idle[next] = 1;
        last = codes[slot][next];
    }
    for (unsigned i = 0; i < n; i++)
        for (unsigned t = 0; idle[i] && t < AF_TILES; t++)
            if (need[t] && at_least(score[slot][i][t], AF_KEEP, top[t]))
                need[t] = 0;
    while (count < most) {
        unsigned best = n, got = 0;
        for (unsigned i = 0; i < n; i++) {
            unsigned g = 0;
            for (unsigned t = 0; !idle[i] && t < AF_TILES; t++)
                g += need[t] && at_least(score[slot][i][t], AF_KEEP, top[t]);
            if (g > got || (g == got && g && codes[slot][i] < codes[slot][best]))
                best = i, got = g;
        }
        if (best == n || got * 10 < with || got < 2)    /* one tile alone is no group (af.h) */
            break;
        out[count++] = codes[slot][best];
        for (unsigned t = 0; t < AF_TILES; t++)
            if (at_least(score[slot][best][t], AF_KEEP, top[t]))
                need[t] = 0;
    }
    return count;
}
