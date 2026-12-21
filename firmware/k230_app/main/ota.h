/*
 * The K230 image's update over the air (DESIGN.md 5.3.7, tests/test130): asked of the server at the end of every
 * leak check, while the check's Wi-Fi bridge is still up, so every session keeps the image current by itself (state,
 * not an event: a missed update is found by the next check).
 */
#ifndef LEAKCAM_OTA_H
#define LEAKCAM_OTA_H

/* the server's K230 image against the running one (the SHA-256 in the booting slot's K230 header, sent as
 * If-None-Match). Another one: downloaded into the other slot, checked there by the driver (read back, its header's
 * SHA-256), and that slot's record written, so the next power-up boots it.
 * 0: the running image is current; 1: a new image is in the other slot (written now or by an earlier check), a power
 * cycle boots it; -1: failed, said in
 * the log; nothing changed that boots (the old slot keeps booting, the next check asks again) */
int ota_update(const char *host, const char *port);
/* the same for the video image in its own slot (DESIGN.md 5.3.14; ota_nand.h): the slot is read whole against its own
 * header, its SHA-256 (none when it holds no whole image) asked of the server; another one is written and checked
 * there. No restart: the video image never runs while this one does. 0: current; 1: written; -1: failed (said in the
 * log; the slot holds its old image or none, the next check asks again) */
int ota_video_update(const char *host, const char *port);
/* the SPL the same way (GET /v1/images/k230_spl, no image at the server: nothing done). It is taken whole into
 * memory and checked against its own header's SHA-256 before its place is touched; from its first block's erase to
 * its check (256 KB, under a second) the board has no first SPL copy to start a K230 from, so a failed write is
 * written again at once from memory, 3 times (DESIGN.md 5.3.14 "The SPL over the air"). Returns as ota_video_update */
int ota_spl_update(const char *host, const char *port);

#endif
