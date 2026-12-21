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
#define API_HOST_DEFAULT "192.168.1.131"
#define API_PORT_DEFAULT "8443"
#define API_MEDIA_PORT "8090"   /* server/main.go Addr: the K230's uploads (media, the leak check's pictures), plain
                                 * HTTP: the K230 has no TLS yet (k230_app/common/http_post.h); the server keeps this port on
                                 * the LAN also with its public name */

/* THE SERVER'S ADDRESS is a setup parameter (user 2026-12-15, for the feeder and "same for leakcam": "setup should
 * include server address"; DESIGN.md 5.3.34): the phone writes "host[:port]" with the Wi-Fi network (provision.c: BLE
 * characteristic 6, the cable's SERVER line), the credential check runs against it and it is stored with the
 * credentials, flash key api_addr. Both firmwares read it there; a board set up before this (no key) uses the
 * defaults above. The port is the boards' mTLS port; the K230's uploads go to the same host on API_MEDIA_PORT. A
 * dotted address costs no DNS query per check-in; a name works too (lwip_getaddrinfo) */
#define API_ADDR_KEY "api_addr"
#define API_ADDR_CAP 70                      /* "host:port", host up to 63 */
/* the address in use: the stored one, else the default (read from flash at the first call) */
const char *api_host(void);
const char *api_port(void);
/* another address from now on, in RAM (the check of a setup runs against it): "host[:port]", host of letters,
 * digits, '.', '-' (1-63), port 1-65535 (none: the default's). false and nothing changed when it is not that */
bool api_addr_use(const char *s, size_t n);
/* the address in use into flash (written only when it differs); false: the write failed */
bool api_addr_store(void);
/* back to what flash holds (a setup's check failed) */
void api_addr_reload(void);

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
