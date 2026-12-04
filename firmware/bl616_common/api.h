/*
 * The LEAKCAM API (the presence server, server/): the check-in both firmwares make. The network check ends there
 * (user, 2026-11-02: "API reachable should be the end goal of the network test", DESIGN.md 5.3.1): the BLE credential
 * check (ble_pairing.c) and the setup firmware's check of the stored network before it switches to the full
 * firmware run the probe, then this check-in; the full firmware's presence check-in (presence.c) is this alone.
 */
#ifndef LEAKCAM_API_H
#define LEAKCAM_API_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "wifi_check.h"

/* the bench server: server/ on the Windows PC (wired, scheduled task "LEAKCAM server", server/windows; the Pi until
 * 2026-11-12: its 2.4 GHz Wi-Fi limited the video uploads); the product takes the
 * address from the K230 agent later (DESIGN 5.1). The boards' port is mTLS only (tls_link.h, server/mtls.go): the
 * server's name in its certificate is checked (TLS_SERVER_NAME), whatever the address */
#define API_HOST "192.168.1.131"
#define API_PORT "8443"
#define API_MEDIA_PORT "8090"   /* server/main.go Addr: the K230's uploads (media, the leak check's pictures); the
                                 * mTLS port has no such routes */

/* the check-in for this device (POST /v1/poll?id=<id>, the form ssid=<ssid>&<image>=<version>&<metrics.h's>: the
 * SSID for the app, never the passphrase), 200 expected; reads the sensors now (metrics_sample()); path (>=
 * API_PATH_CAP) and body are the caller's, body NULL: not kept. One check-in at a time (the form's SSID is kept here) */
#define API_PATH_CAP (64 + 1)                /* /v1/devices/<id>/crash, /v1/poll?id=<id> */
void api_poll_target(struct wifi_check_target *t, char *path, const char *ssid, size_t ssid_len, char *body,
                     size_t body_cap);

/* the kept crash record for the server: POST /v1/devices/<id>/crash, the form image=..&ver=..&n=..&k=..&t=..&up=..&c=..
 * &pc=..&v=..&ra=..&sp=..&st=..&bt=<hex,...>; 200 expected; false with no record. path >= API_PATH_CAP, form >=
 * API_CRASH_FORM_CAP; *count: the record's count, for crash_rec_sent() (DESIGN.md 5.3.3) */
#define API_CRASH_FORM_CAP 768   /* with a fatal error's message (m=, up to 216 encoded) and 16 addresses */
bool api_crash_target(struct wifi_check_target *t, char *path, char *form, uint32_t *count);

#endif
