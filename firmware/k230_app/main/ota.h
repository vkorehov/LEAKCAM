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

#endif
