/*
 * The room's light per block and the white balance per block (DESIGN.md 5.3.21 "Light profiles per block"; user
 * 2026-11-19: "finally make 4..5 profiles and apply per block"). From the probe with the LEDs off (vicap_cap.c
 * light_blocks, flicker.c) each block of the 4x3 map gets a light kind; the ISP gets the preset of the kind that lights
 * most of the picture; every other block's colour is moved towards its own kind's preset on the NV12 UV plane before
 * the JPEG, blended between the block centres (no seams).
 * Under the LEDs a block's light is a mix of theirs and the room's: its gains are the mix's, by the shares measured
 * (light_mix; tests/test166, 2026-12-22).
 * The thresholds are provisional until the bench's light sessions (tests/test157) set them.
 */
#ifndef LEAKCAM_LIGHTMAP_H
#define LEAKCAM_LIGHTMAP_H

#include <stdbool.h>
#include <stdint.h>

#include "flicker.h"

/* the kinds by colour; flicker is apart (struct flicker, sent per block): it only tells a lamp from daylight (user
 * 2026-11-19: "if warm_lamp maybe cold_lamp?", "gas lamp are worth special category? flicker can be orthogonal
 * parameter and present in all except daylight?"). Gas discharge is a cold (or warm) lamp: each board learns its kinds'
 * presets where it hangs, so its fluorescent tubes' green and their matrix are in that board's cold lamp preset */
enum light_kind { LK_DARK, LK_DIM, LK_DAYLIGHT, LK_WARM, LK_COLD, LK_KINDS };
#define LK_LETTERS "dmswc"           /* one letter per kind (the shot line's kinds=): dark, dim, sun, warm, cold */

#define LK_DARK_LIGHT   5.0f    /* a block's light (brightness per second of exposure x gain) below it: dark. The bench
                                 * 2026-11-18: 100 % dark 0 (every block), "70 % dark" ~9-12 (3-4 at 338 ms), whose
                                 * LED colour differs (user: "clearly previous 70% dark color correction doesnt apply") */
#define LK_WARM_RB      1.6f    /* the block's red / blue as the sensor sees it (the white balance's gains divided out)
                                 * from which a lit block is warm. Judged on the probe's colour as seen it flapped: the
                                 * probe runs under the last shot's preset, so the warm preset made the lamp look grey
                                 * (daylight), the daylight one warm again (test155, 2026-11-19). The bench's warm ceiling
                                 * lamp reads 2.35-2.6 under either preset, daylight ~1.0 */
#define LK_LAMP_FLICKER 1.0f    /* a block's flicker strength (%, flicker.c) from which its light is a lamp, not daylight */

struct light_probe {                    /* one camera's probe with the LEDs off */
    uint8_t y[FLK_GH][FLK_GW];          /* brightness per block (0-255) */
    int8_t u[FLK_GH][FLK_GW], v[FLK_GH][FLK_GW];   /* colour: NV12 offsets from grey */
    float exp;                          /* the probe's exposure (time x gain, s) */
    uint16_t gain_r, gain_b;            /* the white balance's red and blue gains on the camera during the probe (1024 =
                                         * 1.0; 0: 1.0): divided out, the colour is the light's, not the preset's */
    struct flicker flk;                 /* flicker.c; flk_rc != 0: not measured (dark) */
    int flk_rc;
};

/* each block's kind; leds: the shot is lit by the LEDs (the dark profile chosen for the picture) */
void light_kinds(const struct light_probe *p, bool leds, uint8_t kind[FLK_GH][FLK_GW]);
/* the kind that lights most of the picture (the ISP's preset): the most blocks, ties to the brighter */
enum light_kind light_main(const struct light_probe *p, const uint8_t kind[FLK_GH][FLK_GW]);
/* a lit picture's light per block: the room's share of it, 0..1 (the rest is the LEDs'). probe_y / probe_exp: the
 * room alone (LEDs off), y / exp: the picture; brightness goes with the square root of the light (the ISP's tone curve,
 * as shot.c room_need) */
void light_share(const uint8_t probe_y[FLK_GH][FLK_GW], float probe_exp, const uint8_t y[FLK_GH][FLK_GW], float exp,
                 float share[FLK_GH][FLK_GW]);
/* each block's own gains {red, blue}: its kind's preset; a dim block (the LEDs' light mixed with the room's), with
 * share given, the mix of the LEDs' preset (dark) and its room_kind's by its share. Without one of those two presets,
 * or share NULL: dim's own. {0, 0}: no preset */
void light_mix(const uint8_t kind[FLK_GH][FLK_GW], const uint8_t room_kind[FLK_GH][FLK_GW],
               const float share[FLK_GH][FLK_GW], const uint16_t gains[LK_KINDS][2], const bool have[LK_KINDS],
               uint16_t own[FLK_GH][FLK_GW][2]);
/* the colour shift per block (NV12 U, V units) that moves a block of brightness y from the gains the ISP used (the
 * main kind's, {red, blue}, 1024 = 1.0) to its own (light_mix); no gains: no shift */
void light_shifts(const uint16_t own[FLK_GH][FLK_GW][2], const uint16_t used[2], const uint8_t y[FLK_GH][FLK_GW],
                  float du[FLK_GH][FLK_GW], float dv[FLK_GH][FLK_GW]);
/* the shifts applied to an NV12 UV plane (w x h luma size), bilinear between the block centres; 0 when all are ~0 */
int light_apply(uint8_t *uv, unsigned w, unsigned h, unsigned stride, const float du[FLK_GH][FLK_GW],
                const float dv[FLK_GH][FLK_GW]);
const char *light_kind_name(enum light_kind k);

#endif
