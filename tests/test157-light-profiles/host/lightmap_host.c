/*
 * test157, on this machine: firmware/k230_app/common/lightmap.c on made probes: each block's light kind (dark, dim, daylight,
 * warm lamp, cold lamp; flicker apart: it tells a lamp from daylight), the main kind, the colour shift per block between the kinds' presets, the shift applied
 * to an NV12 UV plane (smooth between the block centres).
 *   lightmap_host     prints CHECK pass|FAIL <name>: <detail>
 */
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lightmap.h"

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

static void fill(struct light_probe *p, unsigned y, int u, int v, float exp, float flk_strength, int flk_rc)
{
    memset(p, 0, sizeof(*p));
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++) {
            p->y[r][c] = (uint8_t)y;
            p->u[r][c] = (int8_t)u;
            p->v[r][c] = (int8_t)v;
            p->flk.block[r][c] = flk_strength;
        }
    p->exp = exp;
    p->flk_rc = flk_rc;
    p->flk.hz = flk_strength > 0 ? 100 : 0;
    p->flk.strength = flk_strength;
}

static int all(const uint8_t k[FLK_GH][FLK_GW], int want)
{
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++)
            if (k[r][c] != want)
                return 0;
    return 1;
}

static const char *map(const uint8_t k[FLK_GH][FLK_GW])
{
    static char b[128];
    int n = 0;
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++)
            n += snprintf(b + n, sizeof(b) - n, "%s%c", c ? "" : r ? "/" : "", LK_LETTERS[k[r][c]]);
    return b;
}

int main(void)
{
    struct light_probe p;
    uint8_t k[FLK_GH][FLK_GW];

    fill(&p, 0, 0, 0, 0.351f, 0, -1);
    light_kinds(&p, true, k);
    check("100 % dark (every block 0 at 351 ms), LEDs: every block dark, main dark",
          all(k, LK_DARK) && light_main(&p, k) == LK_DARK, "%s", map(k));

    fill(&p, 3, 0, 2, 0.338f, 0, -1);
    light_kinds(&p, true, k);
    check("the bench's 70 % dark (3 at 338 ms = 9 a second), LEDs: dim, not dark", all(k, LK_DIM), "%s", map(k));

    fill(&p, 100, 3, -2, 0.010f, 0, 0);
    light_kinds(&p, false, k);
    check("daylight (bright, steady, cool): daylight", all(k, LK_DAYLIGHT) && light_main(&p, k) == LK_DAYLIGHT, "%s",
          map(k));

    /* the made colours are the sensor's (the probe's gains 1.0): red / blue a halogen ~2.5, a warm LED ~2.1, daylight
     * and cold lamps ~1 (lightmap.h LK_WARM_RB) */
    fill(&p, 100, -25, 30, 0.020f, 4.0f, 0);
    light_kinds(&p, false, k);
    check("a halogen (warm, 4 % flicker): warm lamp", all(k, LK_WARM), "%s", map(k));

    fill(&p, 100, -20, 24, 0.020f, 0, 0);
    light_kinds(&p, false, k);
    check("a warm LED lamp (warm, steady): warm lamp", all(k, LK_WARM), "%s", map(k));

    fill(&p, 100, 0, 1, 0.020f, 30.0f, 0);
    light_kinds(&p, false, k);
    check("a cool fluorescent tube (30 % flicker): cold lamp", all(k, LK_COLD), "%s", map(k));

    fill(&p, 100, 2, -1, 0.020f, 3.0f, 0);
    light_kinds(&p, false, k);
    check("a cool LED lamp on PWM (3 % flicker): cold lamp, not daylight", all(k, LK_COLD), "%s", map(k));

    fill(&p, 100, -22, 26, 0.020f, 30.0f, 0);
    light_kinds(&p, false, k);
    check("a warm fluorescent (warm, 30 % flicker): warm lamp (flicker apart, the colour picks)", all(k, LK_WARM),
          "%s", map(k));

    fill(&p, 100, 3, -2, 0.010f, 0, 0);
    light_kinds(&p, false, k);
    check("cool and steady: daylight", all(k, LK_DAYLIGHT), "%s", map(k));

    fill(&p, 100, 3, -2, 0.010f, 0, 0);
    for (int r = 0; r < FLK_GH; r++)
        for (int c = FLK_GW / 2; c < FLK_GW; c++)
            p.u[r][c] = -25, p.v[r][c] = 30, p.flk.block[r][c] = 4.0f, p.y[r][c] = 60;
    p.flk.hz = 100;
    light_kinds(&p, false, k);
    int left = 1, right = 1;
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++)
            c < FLK_GW / 2 ? (left &= k[r][c] == LK_DAYLIGHT) : (right &= k[r][c] == LK_WARM);
    enum light_kind main = light_main(&p, k);
    check("a window on the left, a halogen on the right: per block; the main kind the brighter half (daylight)",
          left && right && main == LK_DAYLIGHT, "%s, main %s", map(k), light_kind_name(main));

    /* the probe runs under the last shot's preset (test155 2026-11-19: the kind flapped warm, daylight, warm): the
     * bench's warm lamp seen grey under the warm preset (r 1042, b 2450) is still warm; daylight seen through the warm
     * preset (very blue) still daylight; the lamp seen through the daylight preset (r 1246, b 2084) warm */
    struct light_probe q;
    fill(&q, 100, 0, 0, 0.020f, 0, 0);
    q.gain_r = 1042, q.gain_b = 2450;
    uint8_t kq[FLK_GH][FLK_GW];
    light_kinds(&q, false, kq);
    check("the warm lamp seen grey through the warm preset: warm (the gains divided out)", all(kq, LK_WARM), "%s", map(kq));
    fill(&q, 100, 30, -31, 0.010f, 0, 0);
    q.gain_r = 1042, q.gain_b = 2450;
    light_kinds(&q, false, kq);
    check("daylight seen blue through the warm preset: daylight", all(kq, LK_DAYLIGHT), "%s", map(kq));
    fill(&q, 100, -13, 14, 0.020f, 0, 0);
    q.gain_r = 1246, q.gain_b = 2084;
    light_kinds(&q, false, kq);
    check("the warm lamp seen through the daylight preset (the bench's -13/+14): warm", all(kq, LK_WARM), "%s", map(kq));

    /* the shifts: daylight's gains for the ISP, the warm blocks moved to the warm preset */
    uint16_t gains[LK_KINDS][2] = { { 1745, 1650 }, { 1700, 1700 }, { 1300, 1900 }, { 1000, 2600 }, { 1250, 2100 } };
    bool have[LK_KINDS] = { true, true, true, true, true };
    uint8_t py[FLK_GH][FLK_GW];
    memset(py, 105, sizeof(py));
    float du[FLK_GH][FLK_GW], dv[FLK_GH][FLK_GW];
    uint16_t own[FLK_GH][FLK_GW][2];
    light_mix(k, k, NULL, gains, have, own);
    light_shifts(own, gains[main], py, du, dv);
    check("the main kind's blocks: no shift", fabsf(du[0][0]) < 0.01f && fabsf(dv[0][0]) < 0.01f, "du %.2f dv %.2f",
          du[0][0], dv[0][0]);
    check("the warm blocks: bluer and less red (the warm preset's lower red, higher blue gain)",
          du[0][3] > 5 && dv[0][3] < -5, "du %.2f dv %.2f", du[0][3], dv[0][3]);
    have[LK_WARM] = false;
    light_mix(k, k, NULL, gains, have, own);
    light_shifts(own, gains[main], py, du, dv);
    check("a kind without a preset yet: no shift", fabsf(du[0][3]) < 0.01f && fabsf(dv[0][3]) < 0.01f,
          "du %.2f dv %.2f", du[0][3], dv[0][3]);

    /* our LEDs mixed with the room's light, the board's presets of 2026-12-22 (tests/test166) */
    uint16_t bench[LK_KINDS][2] = { { 1955, 1397 }, { 1840, 1668 }, { 1490, 1483 }, { 1354, 1847 }, { 0, 0 } };
    bool known[LK_KINDS] = { true, true, true, true, false };
    uint8_t dim[FLK_GH][FLK_GW], sun[FLK_GH][FLK_GW], cold[FLK_GH][FLK_GW], pr[FLK_GH][FLK_GW];
    float share[FLK_GH][FLK_GW];
    memset(dim, LK_DIM, sizeof(dim));
    memset(sun, LK_DAYLIGHT, sizeof(sun));
    memset(cold, LK_COLD, sizeof(cold));
    memset(pr, 94, sizeof(pr));
    light_share(pr, 0.1725f, py, 0.1386f, share);
    check("14:00 on 2026-12-22 (the room 94 at 172 ms, lit 105 at 139 ms): the room gives 64 %",
          fabsf(share[1][1] - 0.644f) < 0.01f, "%.3f", share[1][1]);
    light_mix(dim, sun, share, bench, known, own);
    check("its gains between daylight's and the LEDs', by the shares (r 1629 b 1451)",
          abs(own[1][1][0] - 1629) <= 3 && abs(own[1][1][1] - 1451) <= 3, "r %u b %u", own[1][1][0], own[1][1][1]);
    light_shifts(own, bench[LK_DIM], py, du, dv);
    check("less red and less blue than dim's preset gave (the pink taken out)", dv[1][1] < -3 && du[1][1] < -3,
          "du %.1f dv %.1f", du[1][1], dv[1][1]);
    memset(pr, 3, sizeof(pr));
    light_share(pr, 0.338f, py, 0.351f, share);
    light_mix(dim, sun, share, bench, known, own);
    check("the 70 % dark room (3 at 338 ms): the LEDs' own gains within 1 %",
          abs(own[0][0][0] - 1955) < 20 && abs(own[0][0][1] - 1397) < 14, "r %u b %u", own[0][0][0], own[0][0][1]);
    memset(pr, 200, sizeof(pr));
    light_share(pr, 0.1f, py, 0.1f, share);
    light_mix(dim, sun, share, bench, known, own);
    check("a probe brighter than the picture: all room light, daylight's gains", share[0][0] == 1 &&
          own[0][0][0] == 1490 && own[0][0][1] == 1483, "share %.2f r %u b %u", share[0][0], own[0][0][0], own[0][0][1]);
    light_mix(dim, cold, share, bench, known, own);
    check("the room's kind without a preset yet: dim's own", own[0][0][0] == 1840 && own[0][0][1] == 1668, "r %u b %u",
          own[0][0][0], own[0][0][1]);
    memset(pr, 0, sizeof(pr));
    light_share(pr, 0, pr, 0.1f, share);
    check("a black picture and no probe exposure: no room light, no division by 0", share[0][0] == 0, "%.2f",
          share[0][0]);

    /* applied to a flat UV plane */
    const unsigned w = 640, h = 480, cw = w, chh = h / 2;
    uint8_t *uv = malloc(cw * chh);
    memset(uv, 128, cw * chh);
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++)
            du[r][c] = 10, dv[r][c] = 0;
    light_apply(uv, w, h, cw, du, dv);
    check("a uniform shift: U +10 everywhere, V untouched", uv[0] == 138 && uv[1] == 128 &&
          uv[(chh - 1) * cw + cw - 2] == 138 && uv[(chh - 1) * cw + cw - 1] == 128, "U %u V %u, last U %u V %u", uv[0],
          uv[1], uv[(chh - 1) * cw + cw - 2], uv[(chh - 1) * cw + cw - 1]);
    memset(uv, 128, cw * chh);
    for (int r = 0; r < FLK_GH; r++)
        for (int c = 0; c < FLK_GW; c++)
            du[r][c] = c < FLK_GW / 2 ? 0 : 20, dv[r][c] = 0;
    light_apply(uv, w, h, cw, du, dv);
    int jump = 0, mono = 1;
    for (unsigned x = 2; x < cw; x += 2) {
        int d = (int)uv[(chh / 2) * cw + x] - (int)uv[(chh / 2) * cw + x - 2];
        jump = abs(d) > jump ? abs(d) : jump;
        mono &= d >= 0;
    }
    check("a step between two halves: blended, no seam (at most 1 a pixel, rising)",
          jump <= 1 && mono && uv[(chh / 2) * cw] == 128 && uv[(chh / 2) * cw + cw - 2] == 148,
          "largest step %d, left %u right %u", jump, uv[(chh / 2) * cw], uv[(chh / 2) * cw + cw - 2]);
    memset(du, 0, sizeof(du));
    memset(dv, 0, sizeof(dv));
    memset(uv, 128, cw * chh);
    check("no shifts: nothing done (0), the plane untouched", light_apply(uv, w, h, cw, du, dv) == 0 && uv[5] == 128,
          "");
    free(uv);
    return fails ? 1 : 0;
}
