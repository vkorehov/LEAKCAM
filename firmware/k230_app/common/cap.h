/*
 * Multi-camera capture, one frame per camera at the OV5647's native 2592x1944: the product job's (job.c), implemented
 * in vicap_cap.c on MPP VICAP (node = camera slot, 0 = CSI0 CAM2/J4, 1 = CSI2 CAM1/J5).
 */
#ifndef LEAKCAM_CAP_H
#define LEAKCAM_CAP_H

#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>

#include "flicker.h"

#define CAP_MAX_CAMS 3
#define CAP_NBUF     4

/* Exposure is ours, not the ISP's (auto exposure off, user 2026-11-12: "minimise energy waste": the ISP's AE took
 * 14-40 frames with the LEDs on, it starts each shot from the dark room's maximum). A shot sets the camera's last good
 * exposure, the LEDs go on (job.c), CAP_APPLY frames pass while the light and the setting land, then the frame is
 * measured: kept when its mean is within CAP_TARGET * [CAP_LOW, CAP_HIGH], else the exposure corrected by the ratio
 * (squared: the picture has gamma) and measured again CAP_APPLY + 1 frames later; at most settle + 1 frames. */
extern unsigned cap_target;       /* the metering's target now: CAP_TARGET_DEFAULT, or the test's `target=` (job.c) */
#define CAP_TARGET        cap_target
#define CAP_TARGET_DEFAULT 105    /* mean of the sparse luma sample (0-255). 90 until 2026-11-14 (the ISP's own AE settled
                                   * at 82-100); user: "better to keep pictures on lighter side": the pictures at 102
                                   * looked right, the ones at 73 dark */
#define CAP_LOW           0.90f   /* the band a kept frame's and a stream's brightness is held in: 95-115 (user 2026-11-14:
                                   * "we want perfect exposure"; 0.75-1.30 before: the same scene rested at 73 after a
                                   * disturbance and 102 before it, test150) */
#define CAP_HIGH          1.10f
#define CAP_APPLY         2       /* frames between a change (LEDs, exposure) and the first frame showing it */
#define CAP_WARMUP        16      /* frames dropped after the stream starts (the sensor's first ~14 are black) */
#define CAP_BLACK         4       /* a mean below it is a black frame */
#define CAP_LAMP_Y        250     /* a probe pixel at or above it is clipped: light straight into the lens */
#define CAP_LAMP_SHARE    0.01f   /* a block with this share of clipped probe pixels holds a light source (provisional:
                                   * the bench's ceiling lamp, 2026-11-19; a flat white wall at the probe's exposure
                                   * stays far below it) */
#define CAP_LAMP_NEAR     0.75f   /* ... and its mean at least this share of the camera's brightest block (the halo
                                   * around a lamp clips too at a long exposure: 0.66 of the lamp's mean, 2026-11-19) */
#define CAP_T_MIN         0.000065f   /* the native 2592x1944 mode: from 2 lines of 32.5 us; analog gain 1 .. 8 */
/* The longest exposure time: the frame is stretched for it (the sensor's VTS, install.sh's ov5647 patch), so a dark
 * picture is a long exposure at low gain instead of 66 ms at 8x (user 2026-11-18: "in dark environments it is
 * acceptable to sacrifice framerate in favour of recognizable picture", "rise exposure to optimum"; camera 0 in the
 * dark room was 66 ms x 8, noise 0.45 against 0.06-0.09 lamp-lit). Up to CAP_T_FRAME the stream keeps its 15 fps;
 * longer, the frame rate falls to 1 / the exposure (a video or a session in the dark too, user: "do it just with
 * reduced framerate for dark mode"). Time first, then gain (vicap_cap.c set_exposure). DESIGN.md 5.3.21. */
#define CAP_T_FRAME       0.066f      /* the 15 fps frame: 2039 lines */
#define CAP_T_LONG        0.066f      /* the longest by default: the 15 fps frame, gain up to 8 after it. The reference
                                       * pictures (tests/test154/reference, 2026-11-18 21:20 UTC) were taken so; 0.528 (time
                                       * before gain, test155) made the next morning's pictures blurred next to them (user
                                       * 2026-11-19: "always tune cameras to match"). Longer only by `tmax=` until a dark-room
                                       * comparison shows it at least as sharp as the reference */
#define CAP_T_TOP         1.000f      /* the most a test may set (`tmax=`, job.c); the patch's VTS allows ~1.04 s */
extern float cap_t_max;               /* the longest now: CAP_T_LONG, or the test's `tmax=<ms>` */
#define CAP_T_MAX         cap_t_max
/* a frame's wait: the longest frame twice over, at least 1 s */
#define CAP_FRAME_TIMEOUT_MS ((int)(1000.0f + 2000.0f * cap_t_max))
#define CAP_G_MIN         1.0f
#define CAP_G_MAX         8.0f
#define CAP_EXP_DEFAULT   0.010f  /* exposure x gain (s) before any shot was measured */
#define CAP_AMBIENT_MAX   0.132f  /* the room's light is enough without the LEDs when the target needs at
                                               * most this (66 ms at gain 2: noise averages out in the 320x240
                                               * compare, little motion blur) (user 2026-11-12: "adapt to the external
                                               * light, less LED needed by day") */

#define CAP_SMALL_W 320               /* channel 1: the whole picture scaled by the ISP, the leak check's size */
#define CAP_SMALL_H 240

#define CAP_DEFAULT_NODES { 0, 1 }     /* VICAP devices 0 (CSI0) and 1 (CSI2) */

#define CAP_RGB_W 224              /* the probe frame handed to the photographer net (struct cap_cam probe_rgb) */
#define CAP_RGB_H 168

struct cap_cam {
    unsigned node;                 /* backend's camera handle, see above */
    unsigned slot;                 /* set by the backend: 0 = CSI0 CAM2 (J4), 1 = CSI2 CAM1 (J5) */
    unsigned width, height, stride;
    void *buf[CAP_NBUF];
    size_t len[CAP_NBUF];
    unsigned frames;               /* frames dequeued in the last grab (the kept one is the last) */
    unsigned kept;                 /* the grab has its frame */
    unsigned stacked;              /* the held frame is the mean of this many frames (cap_stack_all; 1: one) */
    unsigned mean;                 /* the kept frame's mean brightness (sparse sample, 0-255) */
    unsigned follow_n;             /* cap_stream's frames of this camera: every CAP_FOLLOW_EVERY-th is measured */
    unsigned follows;              /* ... and its exposure steps since the cameras were opened */
    unsigned fw, fh;               /* the frame cap_release_all() hands over: its size (native, or 320x240) */
    uint8_t trace[64];             /* every frame's mean brightness in the last grab (the first 64): the AE curve */
    float exp;                     /* exposure time x analog gain (s): the last good one, the next shot starts from it
                                    * (0: CAP_EXP_DEFAULT); the caller may set it before the grab (job.c keeps it) */
    unsigned tries;                /* exposures set in the last grab (1 = the first guess was good) */
    unsigned ambient;              /* cap_ambient(): the room's light, mean of a frame with the LEDs off ... */
    float ambient_exp;             /* ... at this exposure */
    uint8_t blk_y[FLK_GH][FLK_GW]; /* ... per block: its brightness (DESIGN.md 5.3.21 "Light profiles per block") */
    int8_t blk_u[FLK_GH][FLK_GW];  /* ... and colour: NV12 U, V offsets from grey (+u bluer, +v redder) */
    int8_t blk_v[FLK_GH][FLK_GW];
    uint16_t lamp_mask;            /* ... the blocks where light faces the camera (a lamp, a window in view): bit
                                    * r * FLK_GW + c set when CAP_LAMP_SHARE of its pixels clip in the probe and its
                                    * mean is at least CAP_LAMP_NEAR of the brightest block's. The metering skips them (frame_mean) until the next probe; the white balance's main
                                    * kind does not count them (job.c). DESIGN.md 5.3.21 "The KPU is the photographer",
                                    * step 1 (user 2026-11-19: a lamp facing camera 0 blew out the room) */
    uint8_t *probe_rgb;            /* the caller's CAP_RGB_H x CAP_RGB_W x 3 bytes (R plane, G plane, B plane) or NULL:
                                    * cap_ambient() writes the probe frame there, as the ISP gave it (the photographer
                                    * net's input, photonet.h) */
    struct flicker flk;            /* cap_flicker(): the room's flicker, per block */
    int flk_rc;                    /* ... 0 measured, -1 too dark or no frames */
};

/* open + format every camera (sorted by node), then map and queue buffers; each sensor starts at its cams[i].exp
 * (0: CAP_EXP_DEFAULT): the caller's persisted one, so a cold start probes the room as the running program would */
/* called right after the VB init, before the camera pipelines take the kernel heap (NULL: none): the microphone opens
 * there (job.c open_cams). Canaan's kernel audio driver (libaudio.a ai_dev_i2s.o) starts two threads with 320 KB
 * stacks each and starts them without checking the create: after a camera close and reopen no 320 KB block was left
 * in the 9 MB kernel heap the pipelines fill, and the unchecked rt_thread_startup(NULL) crashed the kernel
 * (2026-11-19, tests/test160) */
extern void (*cap_vb_up)(void);
int cap_open_all(struct cap_cam *cams, int n, unsigned width, unsigned height);
/* frames to pass after the light changed (the LEDs switched on for a shot) before one is kept: the ISP's white balance
 * is still the room's and needs them to follow (2026-11-13: the J5 camera's LED shots blue, red 0.38-0.75 x blue,
 * its room-light shots and its streams neutral). Set by the caller per grab, 0: none */
#define CAP_LIGHT_FRAMES  3
extern unsigned cap_light_frames;
void cap_lit(int n);               /* the LEDs are fully on now: only frames exposed after this are kept (vicap_cap.c) */
extern unsigned cap_curve;         /* 1: no frame is kept before settle + 1, every mean traced (job.c's `curve` token) */
void rawpack_writers(void);        /* rawpack.c: the raw writers' line lengths packed, after the start */
/* the room's light now: a 320x240 frame per camera (the LEDs off: the caller's; the frame in flight skipped), its mean
 * at the exposure in use (c->ambient, c->ambient_exp); 2 frames. 0, -1: no frame */
int cap_ambient(struct cap_cam *cams, int n, int timeout_ms);
/* one frame per camera from the running streams (started by cap_open_all), small: the 320x240 channel (the leak
 * check), else the native one (pictures): the first whose brightness is in the
 * target band under the exposure set for it, at most settle + 1 frames; each kept frame stays held (no copy: a
 * native NV12 frame is 7.6 MB) until cap_release_all(), so the LEDs can go off before the frames are worked on */
/* the room's flicker (flicker.h): every camera at CAP_FLK_T x CAP_FLK_G with the LEDs off (the caller's), two
 * frames in a row of the 320x240 channel, measured (c->flk, c->flk_rc), the exposure set back; ~7 frames (DESIGN.md
 * 5.3.21 "Flicker"). 0, -1: no frames */
#define CAP_FLK_T       0.002f   /* 2 ms: short against 100 Hz's 10 ms (its bands 94 % deep left; a whole 10 ms: none) */
#define CAP_FLK_G       8.0f     /* the top gain: a lamp room bright enough for the room profile reads ~13 of 255 */
#define CAP_ROW_US      32.5f    /* the sensor's row time in the 2592x1944 mode */
#define CAP_SENSOR_ROWS 1944
int cap_flicker(struct cap_cam *cams, int n, int timeout_ms);
int cap_grab_all(struct cap_cam *cams, int n, int small, unsigned settle, int timeout_ms);
/* a held frame, mapped: the luma (width x height, row stride `stride`) and the NV12 UV plane (height / 2 rows, the
 * same stride); valid only during the call */
typedef void (*cap_frame_fn)(const struct cap_cam *c, const uint8_t *y, const uint8_t *uv, unsigned stride,
                             const void *frame, void *ctx);   /* frame: its k_video_frame_info (the encoder's input) */
/* stacking (DESIGN.md 5.3.21): every camera's held frame becomes the mean of itself and the k - 1 frames after it (the
 * same exposure, the LEDs as they are), in place; k <= 1: nothing. 0, -1 when a frame did not come or map */
int cap_stack_all(struct cap_cam *cams, int n, unsigned k, int timeout_ms);
/* the focus merge (afmerge.h, DESIGN.md 5.3.31), camera `i` of cams, its frame held by cap_grab_all (the lens at
 * rest). begin: the held frame is copied to plain memory and given back (the channel's two output buffers give no
 * second frame while one is held, tests/test159). add: the frame `settle` frames on (the lens was just moved) is laid
 * onto the copy where it is sharper; `shot` 1, 2: which further position; hint: the expected size of that frame's
 * picture against the rest one; *taken: blocks taken, fit[3]: scale, dx, dy. end: the copy goes into a new frame of
 * the camera, held as the shot's frame again. Each 0, or -1: begin - no frame held or no memory (the held frame is
 * as it was); add - no frame, no map or no fit (the copy is as it was); end - no frame for the picture (the camera
 * holds none then: no picture of it in this check) */
int cap_focus_begin(struct cap_cam *cams, int i);
int cap_focus_add(struct cap_cam *cams, int i, unsigned shot, unsigned settle, float hint, unsigned *taken,
                  float *fit, int timeout_ms);
int cap_focus_end(struct cap_cam *cams, int i, int timeout_ms);
/* every held frame to fn (NULL: none), then released to the stream; 0, -1 when a frame could not be mapped */
int cap_release_all(struct cap_cam *cams, int n, cap_frame_fn fn, void *ctx);
/* a video: up to `frames` more frames per camera from the native streams (round-robin, at the rate they come), until
 * the first camera's frames span max_ms of their own time (pts), each to fn as it comes, then released; map: a bit per
 * camera (cams[i]: bit i) whose luma is mapped (the focus session's score; uv NULL), the others' y and uv NULL (the
 * encoder takes the frame itself); 0, -1: a camera gave none */
/* a streaming camera's exposure follows the light (user 2026-11-13: "if environment changes? we should adapt exposure
 * continuously"; 2026-11-14: "exposure should be still dynamic and adapting even during video streaming"): in
 * cap_stream every camera, shown or not, in a session and in a video: every CAP_FOLLOW_EVERY-th frame its luma is
 * mapped for the mean, and outside the band the exposure takes a step towards CAP_TARGET (the ratio to the power 1.5: the
 * picture's gamma would need the square, the rest keeps it from swinging; logged; the step shows CAP_APPLY frames on). The caller keeps cams[i].exp afterwards */
#define CAP_FOLLOW_EVERY 5
/* the test's kick (job.c's `kick=` token): at this frame of a stream each camera's exposure is set to a quarter, which
 * the following must undo; 0: none */
extern unsigned cap_kick_frame;
int cap_stream(struct cap_cam *cams, int n, unsigned frames, unsigned max_ms, unsigned map, cap_frame_fn fn, void *ctx,
               int timeout_ms);
void cap_close_all(struct cap_cam *cams, int n);

#endif
