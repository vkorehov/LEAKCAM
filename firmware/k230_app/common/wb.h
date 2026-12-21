/*
 * The cameras' white balance: one kept preset per light kind (lightmap.h: dark, dim, daylight, warm lamp, cold
 * lamp), the same for both cameras (wb.c; DESIGN.md 5.3.21). The ISP's automatic white balance only finds a preset
 * that is missing; with one kept, every frame in that kind of light gets it. The LEDs' kinds (dark, dim) are corrected
 * by the lit pictures (wb_measure), calibrated to grey within one check when new (wb_calibrating).
 */
#ifndef LEAKCAM_WB_H
#define LEAKCAM_WB_H

#include <stdbool.h>
#include <stdint.h>

#include "lightmap.h"

/* the kept presets read from the flash: once, before the cameras' first shot */
/* the cameras closed: their ISP contexts are gone, the ones the next open makes are learnt afresh (a kept one was
 * written through after a reopen: a page fault in CamerIcIspWbSetGains, 2026-11-19 tests/test160) */
void wb_cams_closed(void);
void wb_load(void);
/* the light kind of the next frames (the picture's main kind, lightmap.c): its preset on both cameras at once;
 * without one the automatic runs and its settled result becomes the preset */
void wb_kind(int kind);
/* the kind now has a preset: a shot need not wait for the automatic white balance */
bool wb_known(void);
/* a lit shot's kept frame (NV12, native or small): its colour measured (seen: R, G, B of the lit scene, 0-255; 0s: not
 * measured), an LED kind's preset pulled towards grey */
void wb_measure(const uint8_t *y, const uint8_t *uv, unsigned w, unsigned h, unsigned stride, unsigned seen[3]);
/* an LED kind still without a preset after the learning frames (the automatic never held steady: our LEDs mixed with
 * a lamp, test150 2026-11-19): its last gains taken as the preset, not grey, for the calibration to finish. true: taken */
bool wb_take(void);
/* the kind's LED preset is not grey yet: the job calibrates (lit frames measured until grey) */
bool wb_calibrating(void);
/* a wb_measure since the last call moved the gains (cleared by the call) */
bool wb_moved(void);
/* the white-balance gains a shot in that kind gets (its preset's, else the AWB's last on camera 0), 1024 = 1.0: sent
 * with the pictures (job.c X-Cam<N>-Shot) */
void wb_gains(int kind, unsigned *r, unsigned *b);
/* the red and blue gains on the cameras now (the current kind's preset, else the AWB's last on camera 0), 1024 = 1.0:
 * the probe's colour is judged with them divided out (lightmap.c) */
void wb_now(unsigned *r, unsigned *b);
/* every kind's red and blue gains and whether it has a preset (lightmap.c light_shifts: the per-block colour) */
void wb_table(uint16_t gains[LK_KINDS][2], bool known[LK_KINDS]);
/* a newly learnt or moved preset written to the flash (the job's thread: not from the ISP's) */
void wb_keep(void);

#endif
