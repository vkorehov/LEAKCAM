/*
 * The leak check (DESIGN.md 5.3.30): its own thread beside the USB relay. One check per CHECK from the BL616: both
 * cameras taken and uploaded, the server's answer waited for. The relay owns the link: it takes the result here and
 * sends DONE,<cam0>,<cam1>,n=<next s>,c=<checkin s> (k230_link.h).
 */
#ifndef LEAKCAM_JOB_H
#define LEAKCAM_JOB_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>

#include "cap.h"

#define JOB_CAMS 2                      /* 0 = CSI0 CAM2 (J4), 1 = CSI2 CAM1 (J5) */
#define JOB_W    2592                   /* the cameras' frame (vicap_cap.c: the OV5647's native mode) */
#define JOB_H    1936                   /* 1944 cropped to whole 16-row blocks (the JPEG encoder, vicap_cap.c) */

/* the thread; it checks only when asked */
void job_start(void);
/* a check (the BL616's CHECK,<why>,<device>,<host>,<port>,<slot>: the RTC, the probe, humidity, asked) */
void job_request(const char *arg);
/* a finished check's result for DONE ("<cam0>,<cam1>,n=<next s>,c=<checkin s>": each camera sent / failed / noserver,
 * the server's answer, -1 none); true once per check (a follow-up kept on gives one more) */
bool job_result(char *buf, size_t len);
/* once, after the last DONE was taken: the check wrote a new K230 image into the other slot (ota.h), the BL616 is
 * to power-cycle the K230 */
bool job_restart(void);

/* one shot of every camera for the pictures (media.c): fn gets each camera's frame mapped (cap.h cap_frame_fn: native
 * NV12, no copy), the LEDs already off; *taken the moment (CLOCK_REALTIME, UTC); the bit mask of the cameras that gave
 * one (bit slot), 0: none. Waits for a running leak check: the cameras are one user's at a time */
int job_shoot(cap_frame_fn fn, void *ctx, struct timespec *taken);
/* job_shoot's shot, then up to `more` frames per camera as they come, until they span more_ms (a video: the LEDs on to
 * the last when lit), each to fn (y, uv NULL after the first) */
int job_video(unsigned more, unsigned more_ms, cap_frame_fn fn, void *ctx, struct timespec *taken);
/* the focus session (focus.c, DESIGN.md 5.3.17): both cameras streaming at once (a switch on the phone is instant: no
 * camera restarts), the LEDs on, their exposures settled once then held, every frame to fn while go(ctx); the luma
 * mapped only for the camera (slot) mapped(ctx) names, -1 none (the others' y NULL: the encoder takes the frame
 * itself); waits for a check or pictures (the cameras are one user's at a time) and holds them off meanwhile; 0, -1:
 * no camera or one failed */
int job_focus(cap_frame_fn fn, void *ctx, bool (*go)(void *ctx), int (*mapped)(void *ctx));
/* the cameras to ignore from now on, bit n = camera n (the person's choice, DESIGN.md 5.3.18): kept in flash
 * (/sdcard/leakcam/ignore), written only when it changes. false: not written */
bool job_ignore(unsigned mask);
/* the cameras opened if they are not (the number open, 0 or -1: none): before any encoder pool, since the video
 * buffers' pool table is set up by the cameras' open (vicap_cap.c cap_open_all). A video or focus session right after
 * the K230's start made its H.265 pools first and got "too many pools!" (the table not set up: no pools allowed),
 * test150 2026-11-19 */
int job_cams(void);
/* the last shot's moment (CLOCK_REALTIME), set before the frames go to fn: for fn itself */
void job_shot_time(struct timespec *t);

#endif
