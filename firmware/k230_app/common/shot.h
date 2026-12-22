/*
 * A lit shot of both cameras, the part every program shares (the normal image's leak check, pictures and focus
 * session: main/job.c; the video image's video: video/video.c). In its steps, each caller adding its own between them:
 *
 *   shot_sim()      the test tokens that change the light (the caller reads its own from the same text)
 *   shot_probe()    one frame with the LEDs off: the room's light per block, its flicker
 *   shot_lights()   room light or the LEDs (on when needed), each block's light kind, the white balance preset of the
 *                   kind lighting most of the picture, learnt or calibrated on small frames when new
 *   ... the caller's own frames (cap.h: cap_grab_all, the focus sweep, stacking) ...
 *   shot_kept()     the shot's facts kept (exposures, white balance), the LEDs off unless a stream follows, every kept
 *                   frame's colour corrected per block, then handed to the caller
 *   shot_stream()   a video's frames after the first, lit the same way, then the LEDs off
 *
 * Light first, LEDs only when it is too dark (user 2026-11-12: "currently you are flashing even if light already
 * present"): the probe says what the room's light gives at the exposure in use; when the target needs at most
 * CAP_AMBIENT_MAX the shot is taken in it, else with the LEDs at the last good LED exposure. Any camera too dark: the
 * LEDs for both (they light both).
 *
 * The cameras stay open for the program's life (shot.c, at cams[]); they are one user's at a time: shot_lock().
 */
#ifndef LEAKCAM_SHOT_H
#define LEAKCAM_SHOT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>

#include "cap.h"
#include "flicker.h"

#define JOB_CAMS 2                      /* 0 = CSI0 CAM2 (J4), 1 = CSI2 CAM1 (J5) */
#define JOB_W    2592                   /* the cameras' frame (vicap_cap.c: the OV5647's native mode) */
#define JOB_H    1936                   /* 1944 cropped to whole 16-row blocks (the JPEG encoder, vicap_cap.c) */

#define SHOT_DIR        "/sdcard/leakcam"
#define SHOT_LIT_FRAMES 2               /* frames to pass after the LEDs went on before one is kept: a camera on a long
                                         * exposure kept its 2nd frame, exposed mostly before the light (2026-11-14:
                                         * J4's wall yellow with the LED white balance, right with the room's) */
#define SHOT_SETTLE     20              /* the most frames before the kept one (1.3 s at 15 fps): our exposure is
                                         * right in 3 (cap.h), each correction 3 more; the ISP's own AE took 14-40 */

/* the last shot: how it was taken (the pictures' X-Cam<N>-Shot, the log) */
struct shot_info {
    bool lit[JOB_CAMS];                 /* with the LEDs, or in the room's light */
    float exp[JOB_CAMS];                /* the kept frame's exposure (time x gain, s) */
    unsigned mean[JOB_CAMS];            /* its brightness (the grab's sparse sample, 0-255) */
    unsigned frames[JOB_CAMS], tries[JOB_CAMS], stacked[JOB_CAMS];
    unsigned ambient[JOB_CAMS];         /* the probe's brightness ... */
    float ambient_exp[JOB_CAMS];        /* ... and exposure (time x gain, s): its mean / this = the room's light */
    unsigned led[2];                    /* the LED power (% of full: white, IR; 0s: room light) */
    unsigned led_ms;                    /* the LEDs on for */
    unsigned seen[JOB_CAMS][3];         /* a lit shot's colour as wb_measure saw it (R, G, B; 0s: room light) */
    unsigned probe_gains[2];            /* the white balance's red, blue gains during the probe (wb_now) */
    struct {                            /* the room's light per block at the probe (LEDs off) */
        struct flicker flk;
        int flk_rc;                     /* 0 measured, -1 too dark, -2 no probe */
        uint8_t y[FLK_GH][FLK_GW];
        int8_t u[FLK_GH][FLK_GW], v[FLK_GH][FLK_GW];
    } light[JOB_CAMS];
    long flk_ms;                        /* the flicker probe's time */
    uint16_t lamp[JOB_CAMS];            /* each camera's lamps in view at the probe (the shot line's lamp=) */
    /* the light kinds (lightmap.c, DESIGN.md 5.3.21 "Light profiles per block"): each block's, the kind whose preset
     * the ISP got, the room's own (the LEDs off) and the last lit shot's (focus sessions) */
    uint8_t kinds[JOB_CAMS][FLK_GH][FLK_GW];
    uint8_t room_kinds[JOB_CAMS][FLK_GH][FLK_GW];   /* each block's kind of the room's light alone */
    float share[JOB_CAMS][FLK_GH][FLK_GW];  /* a lit shot: the room's share of each block's light, 0..1 (lightmap.h
                                             * light_share; 0s: room light, or `roomwb=0`) */
    int main, room_main, led_main;
    struct timespec at;                 /* the moment (CLOCK_REALTIME) */
};
extern struct shot_info shot;

/* what the photographer net sets in a shot instead of the rules (struct shot_run's net; main/job.c's `netctl=`,
 * DESIGN.md 5.3.21 "The photographer net") */
#define NET_METER 1u                    /* the blocks left out of the metering: a light into the camera */
#define NET_LEDS  2u                    /* the LEDs on or off */
#define NET_TIME  8u                    /* the longest exposure time (cap.h cap_t_max) */
#define NET_KIND  4u                    /* in the room's light: each block's light kind, so the white balance's preset */

/* one shot's run through the steps */
struct shot_run {
    bool probed;                        /* shot_probe() got its frame */
    bool leds;                          /* shot_lights(): taken with the LEDs */
    const unsigned *pct;                /* their power, white and IR */
    struct timespec t0;                 /* the LEDs went on (or would have) */
    /* the photographer net's choices, by camera slot: its owner sets them between shot_probe() (which clears net)
     * and shot_lights() (main/job.c; the video image has no net) */
    unsigned net;                       /* NET_*: what the net sets in this shot; the rules set the rest */
    uint16_t net_lamp[JOB_CAMS];        /* NET_METER: the blocks left out of the metering (bits as cap.h lamp_mask) */
    bool net_leds;                      /* NET_LEDS: the room needs the LEDs */
    uint8_t net_kinds[JOB_CAMS][FLK_GH][FLK_GW];   /* NET_KIND: each block's kind of the room's light (lightmap.h) */
};

/* the cameras are one user's at a time (a leak check, the pictures, a video, a focus session) */
void shot_lock(void);
void shot_unlock(void);
/* the cameras opened if they are not, the lock held: the number open (0: none answered, tried again next time) and
 * where they are. Before any encoder pool: the video buffers' pool table is set up by the cameras' open (vicap_cap.c
 * cap_open_all); an H.265 pool made first got "too many pools!" (test150 2026-11-19) */
int shot_cams(struct cap_cam **cams);
/* the same from outside the lock */
int shot_open(void);

/* the test tokens in SHOT_DIR/sim (the K230 console's `echo` appends, `rm` ends it; the last token counts) that change
 * the light: curve, mix=, lit=, kick=, tmax=, target=, ledpct=, roomwb= (main/job.c lists them all). The file's newest text is
 * left in buf (NULs as spaces) for the caller's own tokens */
void shot_sim(char *buf, size_t size);

void shot_probe(struct cap_cam *cams, int n, struct shot_run *r);
/* 0, else the camera error of a white balance frame */
int shot_lights(struct cap_cam *cams, int n, struct shot_run *r);
/* rc: the caller's grab's result (a failed one keeps nothing and gives no frame); stream: a shot_stream() follows, the
 * LEDs stay on. 0, -1: a frame was not released */
int shot_kept(struct cap_cam *cams, int n, struct shot_run *r, int rc, bool stream, cap_frame_fn fn, void *ctx);
/* up to `more` frames per camera as they come, until they span more_ms, each to fn (y, uv NULL) */
int shot_stream(struct cap_cam *cams, int n, struct shot_run *r, unsigned more, unsigned more_ms, cap_frame_fn fn,
                void *ctx);

/* a session of frames under the LEDs without a probe (the focus session): the LEDs on at the last lit shot's kind,
 * each camera from its last LED exposure, its frames counted; ... and its end: where the exposures went, the LEDs off */
void shot_session_begin(struct cap_cam *cams, int n);
void shot_session_end(struct cap_cam *cams, int n);

long shot_since_ms(const struct timespec *t0);

#endif
