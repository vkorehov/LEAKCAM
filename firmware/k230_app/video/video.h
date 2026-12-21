/*
 * The video image's one job (DESIGN.md 5.3.14): the BL616's SHOOT,video,... (k230_link.h) as one H.265 video per
 * camera, native 2592x1936 at 15 fps with the microphone's sound, each sent to the server while it is taken (a chunked
 * upload: the server shows it live and writes the MP4 at its end). Both cameras' encoders need 26-27 MB of RT-Smart's
 * pages; the normal image has 21 MB free beside its program and the photographer net (tests/test164 HISTORY
 * 2026-12-20), this image's program has neither. Its own thread; the program's command loop owns the link and sends
 * the WIFI (bridge.h) and the SENT for it.
 */
#ifndef LEAKCAM_VIDEO_H
#define LEAKCAM_VIDEO_H

#include <stdbool.h>
#include <stddef.h>

/* the thread: the cameras and the microphone opened, then waiting for its SHOOT; version: the build, for the uploads */
void video_start(const char *version);
/* SHOOT's argument, <kind>,<dev>-<unix s>,<cams>,<photos>,<gap_ms>,<secs>,<host>,<port>: a video is taken, any other
 * kind answered as failed (the normal image's) */
void video_request(const char *arg);
/* a finished request's "<uploaded>,<failed>,<skipped>" for SENT; true once per request */
bool video_result(char *buf, size_t len);

#endif
