/*
 * The room's light per block and the white balance per block (lightmap.h; DESIGN.md 5.3.21; tests/test157).
 *
 * A block's light = its probe brightness per second of exposure x gain (one scale for every exposure). Below
 * LK_DARK_LIGHT it is dark; lit while the LEDs light the shot it is dim (the room's light mixed with ours); in the
 * room's light alone: a warm lamp when its red / blue, the probe's gains divided out, is LK_WARM_RB or more; not warm:
 * a cold lamp when it flickers (daylight never does),
 * else daylight (a cool LED lamp on steady current reads as daylight: the KPU net's job, DESIGN.md 5.3.21).
 * The colour shift between two presets for a grey block of brightness Y: R and B scale by the gains' ratios, so
 * dR = Y (r_k / r_m - 1), dB = Y (b_k / b_m - 1); in NV12 (BT.601) dU = -0.169 dR + 0.5 dB, dV = 0.5 dR - 0.081 dB.
 * A dim block's own gains (2026-12-22, tests/test166): one dim preset for every mix was calibrated in the evening with a
 * lamp on (r 1840 b 1668) and turned a room lit mostly by daylight pink (R/G 1.18, B/G 1.16; the same view without the
 * LEDs 0.98 / 0.97). So the mix is worked out per block from what is measured: the room's share of the light.
 * Applied per chroma sample, bilinear between the block centres (the edge blocks' value out to the edges).
 */
#include "lightmap.h"

#include <math.h>
#include <string.h>

/* a block's red / blue as the sensor sees it: its NV12 colour back to R and B (BT.601), each divided by the gain the
 * white balance gave it during the probe */
static float warm_rb(const struct light_probe *p, int r, int c)
{
    float gr = p->gain_r ? p->gain_r / 1024.0f : 1.0f, gb = p->gain_b ? p->gain_b / 1024.0f : 1.0f;
    float red = (p->y[r][c] + 1.402f * p->v[r][c]) / gr, blue = (p->y[r][c] + 1.772f * p->u[r][c]) / gb;
    return blue > 1.0f ? red / blue : red > 1.0f ? 99.0f : 1.0f;
}

void light_kinds(const struct light_probe *p, bool leds, uint8_t kind[FLK_GH][FLK_GW])
{
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            float light = p->exp > 0 ? p->y[r][c] / p->exp : 0;
            enum light_kind k;
            if (light < LK_DARK_LIGHT)
                k = LK_DARK;
            else if (leds)
                k = LK_DIM;
            else if (warm_rb(p, r, c) >= LK_WARM_RB)
                k = LK_WARM;
            else if (p->flk_rc == 0 && p->flk.hz > 0 && p->flk.block[r][c] >= LK_LAMP_FLICKER)
                k = LK_COLD;
            else
                k = LK_DAYLIGHT;
            kind[r][c] = (uint8_t)k;
        }
}

enum light_kind light_main(const struct light_probe *p, const uint8_t kind[FLK_GH][FLK_GW])
{
    unsigned n[LK_KINDS] = { 0 }, sum[LK_KINDS] = { 0 };
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            n[kind[r][c]]++;
            sum[kind[r][c]] += p->y[r][c];
        }
    int best = 0;
    for (int k = 1; k < LK_KINDS; k++)
        if (n[k] > n[best] || (n[k] == n[best] && sum[k] > sum[best]))
            best = k;
    return (enum light_kind)best;
}

void light_share(const uint8_t probe_y[FLK_GH][FLK_GW], float probe_exp, const uint8_t y[FLK_GH][FLK_GW], float exp,
                 float share[FLK_GH][FLK_GW])
{
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            float q = y[r][c] ? (float)probe_y[r][c] / y[r][c] : 0;
            float s = probe_exp > 0 ? q * q * exp / probe_exp : 0;
            share[r][c] = s > 1 ? 1 : s;
        }
}

void light_mix(const uint8_t kind[FLK_GH][FLK_GW], const uint8_t room_kind[FLK_GH][FLK_GW],
               const float share[FLK_GH][FLK_GW], const uint16_t gains[LK_KINDS][2], const bool have[LK_KINDS],
               uint16_t own[FLK_GH][FLK_GW][2])
{
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            int k = kind[r][c], m = room_kind[r][c];
            for (int i = 0; i < 2; i++) {
                own[r][c][i] = have[k] ? gains[k][i] : 0;
                /* a light that needs gain g to look grey gives 1 / g of the channel: the shares' sum, back to a gain */
                if (k == LK_DIM && share && have[LK_DARK] && have[m] && gains[LK_DARK][i] && gains[m][i])
                    own[r][c][i] = (uint16_t)(1.0f / (share[r][c] / gains[m][i] +
                                                      (1 - share[r][c]) / gains[LK_DARK][i]) + 0.5f);
            }
        }
}

void light_shifts(const uint16_t own[FLK_GH][FLK_GW][2], const uint16_t used[2], const uint8_t y[FLK_GH][FLK_GW],
                  float du[FLK_GH][FLK_GW], float dv[FLK_GH][FLK_GW])
{
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            du[r][c] = dv[r][c] = 0;
            if (!own[r][c][0] || !own[r][c][1] || !used[0] || !used[1])
                continue;
            float dr = y[r][c] * ((float)own[r][c][0] / used[0] - 1.0f);
            float db = y[r][c] * ((float)own[r][c][1] / used[1] - 1.0f);
            du[r][c] = -0.169f * dr + 0.5f * db;
            dv[r][c] = 0.5f * dr - 0.081f * db;
        }
}

/* the value at a fractional block position, bilinear, clamped to the outer centres */
static float at(const float m[FLK_GH][FLK_GW], float fy, float fx)
{
    fx = fx < 0 ? 0 : fx > FLK_GW - 1 ? FLK_GW - 1 : fx;
    fy = fy < 0 ? 0 : fy > FLK_GH - 1 ? FLK_GH - 1 : fy;
    int x0 = (int)fx, y0 = (int)fy, x1 = x0 + 1 < FLK_GW ? x0 + 1 : x0, y1 = y0 + 1 < FLK_GH ? y0 + 1 : y0;
    float ax = fx - x0, ay = fy - y0;
    float top = m[y0][x0] * (1 - ax) + m[y0][x1] * ax, bot = m[y1][x0] * (1 - ax) + m[y1][x1] * ax;
    return top * (1 - ay) + bot * ay;
}

int light_apply(uint8_t *uv, unsigned w, unsigned h, unsigned stride, const float du[FLK_GH][FLK_GW],
                const float dv[FLK_GH][FLK_GW])
{
    float big = 0;
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++)
            big = fmaxf(big, fmaxf(fabsf(du[r][c]), fabsf(dv[r][c])));
    if (big < 0.5f)
        return 0;
    unsigned cw = w / 2, ch = h / 2;                /* chroma samples: U, V pairs per row */
    float bw = (float)cw / FLK_GW, bh = (float)ch / FLK_GH;
    float ru[FLK_GW], rv[FLK_GW];                   /* this row's values at the block columns' centres */
    for (unsigned y = 0; y < ch; y++) {
        float fy = (y + 0.5f) / bh - 0.5f;
        for (int c = 0; c < FLK_GW; c++) {
            ru[c] = at(du, fy, (float)c);
            rv[c] = at(dv, fy, (float)c);
        }
        uint8_t *p = uv + (size_t)y * stride;
        for (unsigned x = 0; x < cw; x++) {
            float fx = (x + 0.5f) / bw - 0.5f;
            fx = fx < 0 ? 0 : fx > FLK_GW - 1 ? FLK_GW - 1 : fx;
            int x0 = (int)fx, x1 = x0 + 1 < FLK_GW ? x0 + 1 : x0;
            float ax = fx - x0;
            int u = p[2 * x] + (int)lrintf(ru[x0] * (1 - ax) + ru[x1] * ax);
            int v = p[2 * x + 1] + (int)lrintf(rv[x0] * (1 - ax) + rv[x1] * ax);
            p[2 * x] = (uint8_t)(u < 0 ? 0 : u > 255 ? 255 : u);
            p[2 * x + 1] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
        }
    }
    return 1;
}

const char *light_kind_name(enum light_kind k)
{
    static const char *const n[LK_KINDS] = { "dark", "dim", "daylight", "warm", "cold" };
    return k < LK_KINDS ? n[k] : "?";
}
