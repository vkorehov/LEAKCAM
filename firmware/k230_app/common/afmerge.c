/* Focus merge: see afmerge.h */
#include "afmerge.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#define AFM_GAIN 1.15f          /* a later shot must be this much sharper in a block to replace the earlier one */
#define AFM_STEP 1.0f           /* and by this much (mean gradient levels): grain on a plain block is not detail (the
                                 * recorded ceiling-only view, 2026-12-20: 216 plain blocks went to a blurred shot) */
#define AFM_SMALL 8             /* the small copies: 1/8 size (324 x 243), blurred: the coarse fit */
#define AFM_FINE 2              /* the fine fit on 1/2 size rows, every AFM_ROWS-th row */
#define AFM_ROWS 6
#define AFM_MATCH 0.6f          /* the fitted small copies correlate at least this much, else there is no fit */

/* the mean absolute gradient of a w x h part of a luma plane at (x0, y0) */
static float energy(const uint8_t *y, unsigned stride, unsigned x0, unsigned y0, unsigned w, unsigned h)
{
    unsigned long sum = 0;
    for (unsigned r = 0; r + 1 < h; r++) {
        const uint8_t *p = y + (size_t)(y0 + r) * stride + x0, *q = p + stride;
        for (unsigned c = 0; c + 1 < w; c++)
            sum += (unsigned)abs(p[c + 1] - p[c]) + (unsigned)abs(q[c] - p[c]);
    }
    return (float)sum / (float)((w - 1) * (h - 1));
}

int afm_start(struct afm *m, const uint8_t *y, unsigned w, unsigned h, unsigned stride)
{
    m->w = w, m->h = h, m->stride = stride;
    m->bw = w / AFM_BLOCK, m->bh = h / AFM_BLOCK;
    if (m->bw * m->bh > AFM_BLOCKS || !m->bw || !m->bh)
        return -1;
    for (unsigned by = 0; by < m->bh; by++)
        for (unsigned bx = 0; bx < m->bw; bx++) {
            m->e[by * m->bw + bx] = energy(y, stride, bx * AFM_BLOCK, by * AFM_BLOCK, AFM_BLOCK, AFM_BLOCK);
            m->from[by * m->bw + bx] = 0;
        }
    return 0;
}

/* a 1/n copy (box mean), then blurred 3x3 twice: what both a sharp and a defocused shot of one view still share */
static uint8_t *small_copy(const uint8_t *y, unsigned w, unsigned h, unsigned stride, unsigned n, unsigned *sw,
                           unsigned *sh)
{
    unsigned W = w / n, H = h / n;
    uint8_t *a = malloc((size_t)W * H), *b = malloc((size_t)W * H);
    if (!a || !b) {
        free(a);
        free(b);
        return NULL;
    }
    for (unsigned r = 0; r < H; r++)
        for (unsigned c = 0; c < W; c++) {
            unsigned s = 0;
            for (unsigned i = 0; i < n; i++) {
                const uint8_t *p = y + (size_t)(r * n + i) * stride + c * n;
                for (unsigned j = 0; j < n; j++)
                    s += p[j];
            }
            a[r * W + c] = (uint8_t)(s / (n * n));
        }
    for (int pass = 0; pass < 2; pass++) {
        memcpy(b, a, (size_t)W * H);
        for (unsigned r = 1; r + 1 < H; r++)
            for (unsigned c = 1; c + 1 < W; c++) {
                const uint8_t *p = b + r * W + c;
                a[r * W + c] = (uint8_t)((p[-(int)W - 1] + p[-(int)W] + p[-(int)W + 1] + p[-1] + p[0] + p[1]
                                          + p[W - 1] + p[W] + p[W + 1] + 4) / 9);
            }
    }
    free(b);
    *sw = W, *sh = H;
    return a;
}

/* how well the small copy b, read through (scale, dx, dy), matches a: the correlation over the part b covers,
 * every `step`-th pixel; -2 when under a third of a is covered */
static float match(const uint8_t *a, const uint8_t *b, unsigned W, unsigned H, float scale, float dx, float dy,
                   unsigned step)
{
    double sa = 0, sb = 0, saa = 0, sbb = 0, sab = 0;
    unsigned n = 0, all = 0;
    float cx = (float)W / 2, cy = (float)H / 2;
    for (unsigned r = 2; r + 2 < H; r += step) {
        int v = (int)lroundf(cy + scale * ((float)r - cy) + dy);
        for (unsigned c = 2; c + 2 < W; c += step) {
            int u = (int)lroundf(cx + scale * ((float)c - cx) + dx);
            all++;
            if (u < 0 || v < 0 || u >= (int)W || v >= (int)H)
                continue;
            double pa = a[r * W + c], pb = b[(unsigned)v * W + (unsigned)u];
            sa += pa, sb += pb, saa += pa * pa, sbb += pb * pb, sab += pa * pb;
            n++;
        }
    }
    if (n * 3 < all)
        return -2;
    double va = saa - sa * sa / n, vb = sbb - sb * sb / n;
    return va > 0 && vb > 0 ? (float)((sab - sa * sb / n) / sqrt(va * vb)) : -2;
}

/* the fit of small copy b to a round a start: every scale and shift in the given reach and steps; the best kept */
static float fit(const uint8_t *a, const uint8_t *b, unsigned W, unsigned H, float *scale, float *dx, float *dy,
                 float sreach, float sstep, float dreach, float dstep, unsigned step)
{
    float bs = *scale, bx = *dx, by = *dy, best = -3;
    for (float s = *scale - sreach; s <= *scale + sreach + sstep / 2; s += sstep)
        for (float y = *dy - dreach; y <= *dy + dreach + dstep / 2; y += dstep)
            for (float x = *dx - dreach; x <= *dx + dreach + dstep / 2; x += dstep) {
                float v = match(a, b, W, H, s, x, y, step);
                if (v > best)
                    best = v, bs = s, bx = x, by = y;
            }
    *scale = bs, *dx = bx, *dy = by;
    return best;
}

/* plane p (w x h, stride, `ch` bytes a pixel, channel k) at (x, y), bilinear; the caller keeps (x, y) inside */
static inline unsigned sample(const uint8_t *p, unsigned stride, unsigned ch, unsigned k, float x, float y)
{
    unsigned x0 = (unsigned)x, y0 = (unsigned)y;
    unsigned fx = (unsigned)((x - (float)x0) * 256), fy = (unsigned)((y - (float)y0) * 256);
    const uint8_t *a = p + (size_t)y0 * stride + x0 * ch + k, *b = a + stride;
    unsigned top = a[0] * (256 - fx) + a[ch] * fx, bot = b[0] * (256 - fx) + b[ch] * fx;
    return (top * (256 - fy) + bot * fy + 32768) >> 16;
}

int afm_add(struct afm *m, uint8_t *acc_y, uint8_t *acc_uv, const uint8_t *y, const uint8_t *uv, unsigned shot,
            float scale_hint, float *scale, float *dx, float *dy, unsigned *taken)
{
    unsigned W, H, W2, H2;
    *taken = 0;
    uint8_t *a = small_copy(acc_y, m->w, m->h, m->stride, AFM_SMALL, &W, &H);
    uint8_t *b = small_copy(y, m->w, m->h, m->stride, AFM_SMALL, &W, &H);
    if (!a || !b) {
        free(a);
        free(b);
        return -1;
    }
    /* coarse: the scale within 2 % of the hint in 0.4 % steps (the lens's law holds within 0.3 % on both modules),
     * the shift within 4 small pixels (32 of the frame's) in steps of 2, every third pixel; then finer round the
     * best. The first form (6 %, every shift, every second pixel: 70 M pixel pairs) took most of the 4.4 s a merge
     * step cost on the K230 (2026-12-20, tests/test163) */
    float s = scale_hint, x = 0, yy = 0;
    fit(a, b, W, H, &s, &x, &yy, 0.02f, 0.004f, 4, 2, 3);
    float q = fit(a, b, W, H, &s, &x, &yy, 0.004f, 0.001f, 1, 0.5f, 2);
    free(a);
    free(b);
    if (q < AFM_MATCH)
        return -2;
    /* fine: on half-size copies (a full pixel of the frame = half a pixel there) */
    a = small_copy(acc_y, m->w, m->h, m->stride, AFM_FINE, &W2, &H2);
    b = small_copy(y, m->w, m->h, m->stride, AFM_FINE, &W2, &H2);
    if (!a || !b) {
        free(a);
        free(b);
        return -1;
    }
    x *= (float)AFM_SMALL / AFM_FINE, yy *= (float)AFM_SMALL / AFM_FINE;
    fit(a, b, W2, H2, &s, &x, &yy, 0.001f, 0.0005f, 2, 1, AFM_ROWS);
    fit(a, b, W2, H2, &s, &x, &yy, 0.0005f, 0.00025f, 0.5f, 0.5f, AFM_ROWS);
    free(a);
    free(b);
    x *= AFM_FINE, yy *= AFM_FINE;
    *scale = s, *dx = x, *dy = yy;

    /* which blocks: the shot's own energy over the part it shows of the block (x scale: a larger picture of the
     * same edges has lower gradients), against what the block holds */
    static uint8_t take[AFM_BLOCKS];
    float cx = (float)m->w / 2, cy = (float)m->h / 2;
    for (unsigned by = 0; by < m->bh; by++)
        for (unsigned bx = 0; bx < m->bw; bx++) {
            unsigned i = by * m->bw + bx;
            float u0 = cx + s * ((float)(bx * AFM_BLOCK) - cx) + x, v0 = cy + s * ((float)(by * AFM_BLOCK) - cy) + yy;
            float side = s * AFM_BLOCK;
            take[i] = 0;
            /* a pixel's margin more: the blend below reads half a block round the block's own */
            if (u0 < side / 2 + 1 || v0 < side / 2 + 1 || u0 + 1.5f * side + 2 >= (float)m->w
                || v0 + 1.5f * side + 2 >= (float)m->h)
                continue;
            float e = s * energy(y, m->stride, (unsigned)u0, (unsigned)v0, (unsigned)side, (unsigned)side);
            if (e > AFM_GAIN * m->e[i] && e >= m->e[i] + AFM_STEP) {
                take[i] = 1;
                m->e[i] = e;
                m->from[i] = (uint8_t)shot;
                (*taken)++;
            }
        }
    if (!*taken)
        return 0;
    /* write: each pixel's share of the shot from its four nearest blocks' choices (0 or 1 at their centres, linear
     * between): no hard seam between a taken block and its neighbour */
    for (unsigned r = 0; r < m->bh * AFM_BLOCK; r++) {
        float gy = ((float)r + 0.5f) / AFM_BLOCK - 0.5f;
        int y0 = (int)floorf(gy);
        float fy = gy - (float)y0;
        int ya = y0 < 0 ? 0 : y0, yb = y0 + 1 >= (int)m->bh ? (int)m->bh - 1 : y0 + 1;
        float v = cy + s * ((float)r - cy) + yy;
        uint8_t *out = acc_y + (size_t)r * m->stride;
        uint8_t *ouv = (r & 1) ? NULL : acc_uv + (size_t)(r / 2) * m->stride;
        for (unsigned c = 0; c < m->bw * AFM_BLOCK; c++) {
            float gx = ((float)c + 0.5f) / AFM_BLOCK - 0.5f;
            int x0 = (int)floorf(gx);
            float fx = gx - (float)x0;
            int xa = x0 < 0 ? 0 : x0, xb = x0 + 1 >= (int)m->bw ? (int)m->bw - 1 : x0 + 1;
            unsigned t00 = take[ya * (int)m->bw + xa], t01 = take[ya * (int)m->bw + xb];
            unsigned t10 = take[yb * (int)m->bw + xa], t11 = take[yb * (int)m->bw + xb];
            if (!(t00 | t01 | t10 | t11))
                continue;
            float wgt = ((float)t00 * (1 - fx) + (float)t01 * fx) * (1 - fy) + ((float)t10 * (1 - fx) + (float)t11 * fx) * fy;
            unsigned k = (unsigned)(wgt * 256 + 0.5f);
            if (!k)
                continue;
            float u = cx + s * ((float)c - cx) + x;
            out[c] = (uint8_t)((out[c] * (256 - k) + sample(y, m->stride, 1, 0, u, v) * k + 128) >> 8);
            if (ouv && !(c & 1)) {
                for (unsigned ch = 0; ch < 2; ch++)
                    ouv[c + ch] = (uint8_t)((ouv[c + ch] * (256 - k)
                                             + sample(uv, m->stride, 2, ch, u / 2, v / 2) * k + 128) >> 8);
            }
        }
    }
    return 0;
}
