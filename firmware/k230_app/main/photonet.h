/*
 * The photographer net on the KPU (DESIGN.md 5.3.21 "The photographer net"; user 2026-12-20: "do damn light
 * judging", "and white balance and exposure"): from a camera's probe frame (LEDs off) per block of a 3 x 3 grid the
 * white-balance kind, the exposure profile and whether a light faces the camera, and per frame the LED power
 * and the longest exposure time.
 * MobileNetV2, int8, whole on the KPU (/app/photonet.kmodel in the slot's ROMFS, made by firmware/k230_nn/compile_photographer.py from
 * leakcam-ml step0-photographer-train). Its answer is logged and sent with the picture (the shot line's `netwb=`
 * ... `netctl=`); what job.c's `netctl=` names of it sets the shot (the blocks metered on, the LEDs on or off, the
 * light kind: shot.h NET_*), the rules (lightmap.c, vicap_cap.c) set the rest (tests/test164, test166).
 */
#ifndef LEAKCAM_PHOTONET_H
#define LEAKCAM_PHOTONET_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PN_W 224
#define PN_H 168
#define PN_GRID 3
#define PN_BLOCKS (PN_GRID * PN_GRID)
#define PN_WB_LETTERS  "dmswc"      /* dark, dim, daylight (sun), warm lamp, cold lamp: lightmap.h's letters */
#define PN_EXP_LETTERS "lbnmd"      /* lamp in view, bright, normal, dim, dark */
#define PN_LED_PCT     { 0, 10, 25, 50, 100 }
#define PN_TIME_MS     { 66, 132, 264 }     /* the longest exposure time (leakcam-ml lib/photo_light.py TIMES_MS) */
/* the exposure (time x gain, s) the net's probe frame is scaled to: the net was trained on frames of one fixed
 * exposure at which a daylit room is exposed as a normal picture. PROVISIONAL: 66 ms x gain 3, what the bench's
 * daylit view took (2026-11-20, DESIGN.md 5.3.21); the bench sweeps set it */
#define PN_REF_EXP 0.2f

struct photonet_out {
    uint8_t wb[PN_BLOCKS];          /* per block, row by row: index into PN_WB_LETTERS */
    uint8_t exposure[PN_BLOCKS];    /* index into PN_EXP_LETTERS */
    uint8_t facing[PN_BLOCKS];      /* 0 none, 1 partial, 2 full */
    uint8_t led;                    /* the white LEDs' power the room needs, % */
    uint16_t time_ms;               /* the longest exposure time the shot may use (PN_TIME_MS) */
    unsigned us;                    /* the inference's time, microseconds */
};

/* the net loaded onto the KPU; 0, -1 (said on stderr; photonet_run then fails) */
int photonet_load(void);
/* the net and its tensors freed: they come out of the MMZ, which the cameras, the JPEG and the video encoder share.
 * Kept loaded, the leak record's video found no room for its stream pool (FATAL out of memory at
 * kd_mpi_vb_create_pool(1257472 x 2), 2026-12-20, tests/test164 HISTORY.md): a check loads it, runs it and frees it */
void photonet_unload(void);
/* rgb: PN_H x PN_W pixels, 3 planes (all R, all G, all B), the light's own colour (the white balance's gains
 * divided out) at PN_REF_EXP. 0, -1: not loaded, the KPU failed or gave a value that is no number */
int photonet_run(const uint8_t *rgb, struct photonet_out *out);
/* a probe's pixels made into the net's input, in place: the white balance's red and blue gains (1024 = 1.0)
 * divided out and the brightness scaled from the probe's exposure `exp` (time x gain, s) to PN_REF_EXP, both on
 * linear light */
void photonet_input(uint8_t *rgb, unsigned gain_r, unsigned gain_b, float exp);

#ifdef __cplusplus
}
#endif

#endif
