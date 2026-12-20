/*
 * Network check, for BLE provisioning and before the setup firmware switches to the full one: join the network with the SSID and
 * passphrase, get an address by DHCP, fetch a well-known internet URL and then check in at the LEAKCAM API (api.h:
 * the end goal, DESIGN.md 5.3.1), all on the BL616 itself. The run with the API alone as its target is the presence
 * check-in (presence.c). The K230 is not running meanwhile (wifi_link_claim()), so the BL616 can use the MAC
 * for its own DHCP client. States and codes: wifi_check_calc.h.
 */
#ifndef LEAKCAM_WIFI_CHECK_H
#define LEAKCAM_WIFI_CHECK_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "wifi_check_calc.h"

/* the probe: Android's own connectivity check, a 204 with an empty body; anything else is a
 * captive portal or a filtering proxy */
#define WIFI_CHK_PROBE_HOST "connectivitycheck.gstatic.com"
#define WIFI_CHK_PROBE_PATH "/generate_204"

typedef void (*wifi_check_progress_cb)(enum wifi_check_state state, uint16_t detail);

/* what the run fetches over HTTP once it has an address */
struct wifi_check_target {
    const char *host;                    /* a name or a dotted IP */
    const char *port;                    /* "80" */
    const char *path;                    /* with its query */
    int expect;                          /* the HTTP status that means "reached" */
    char *body;                          /* the answer's body, NUL-terminated (NULL: not kept) */
    size_t body_cap;
    bool api;                            /* the LEAKCAM API (api.h): once it answered, a kept crash record goes too */
    const char *post;                    /* NULL: GET; else POST of this text (a url-encoded form; klog.h: plain) */
    /* or the form written just before the request (the check-in: this run's link figures in it, metrics.h) */
    size_t (*form)(char *buf, size_t cap);
    /* a download (the OTA image, tests/test130): the body handed over piece by piece instead of kept; false stops */
    bool (*sink)(const uint8_t *data, size_t n, void *arg);
    void *sink_arg;
    /* a held check-in (DESIGN.md 5.3.12, the path's wait=<s>: the server answers when it has something for the board
     * or the wait is over): the answer is waited for as long as waiting() says, asked every HOLD_POLL_MS. When it says
     * stop (the radio's next user), the run ends as reached (WIFI_CHK_INTERNET) with an empty body: no failure, the
     * server's hold just ends. Over the mTLS session only */
    bool (*waiting)(void);
    /* more requests on this run's link once the check-in is answered (the K230's console text, bl616_full/klog.h):
     * asked with the last one's result (-1 before the first, 1 reached, 0 failed), it fills x and says true while
     * there is one; x NULL: only the result. At most WIFI_CHK_EXTRA_MAX per run */
    bool (*extra)(struct wifi_check_target *x, int last);
};
#define WIFI_CHK_EXTRA_MAX 8
extern const struct wifi_check_target wifi_check_probe;   /* WIFI_CHK_PROBE_HOST / PATH, 204 */

/* the link of the running (or last) check: the AP the scan picked and the time of each step, 0 = not reached */
struct wifi_check_link {
    int8_t rssi;                         /* dBm, at the scan; the joined AP's own when no scan ran (the remembered AP) */
    uint8_t channel;
    uint32_t scan_ms, join_ms, dhcp_ms;
};
const struct wifi_check_link *wifi_check_last_link(void);

/* THE REMEMBERED AP: the access point of the last join, flash key wifi_ap, for the SSID it belongs to. One record for
 * both joins: the K230 bridge's (wifi_link.c, since test100 2026-10-25) and, since 2026-12-15, the BL616's own
 * check (wifi_check_run: the presence check-in and the setup's checks), which scanned every channel until then
 * (~1.0 s of a check-in, measured on the feeder's same code: scan step 1010 -> 22 ms). Written only when it changes */
struct wifi_check_ap {
    uint8_t channel;
    uint8_t bssid[6];
    uint8_t ssid_len;
    char ssid[32];                       /* not NUL-terminated */
};
bool wifi_check_ap_recall(const char *ssid, size_t ssid_len, struct wifi_check_ap *ap);
void wifi_check_ap_remember(const struct wifi_check_ap *ap);

/* Blocking, from a task of its own; claims the radio (WIFI_OWNER_CHECK) for the run. One run at a time:
 * a second caller waits for the first (the BLE check and a presence check-in). Reports each step
 * through progress and returns the last state: WIFI_CHK_INTERNET when the target answered with its
 * status and then api (when not NULL) with its own, else a failure (with *detail): WIFI_CHK_NO_API when only the API
 * failed (no new progress state: an app treats every state from WIFI_CHK_SAVED up as final). The station is disconnected and its DHCP client stopped
 * on return. Takes up to about a minute. */
enum wifi_check_state wifi_check_run(const char *ssid, size_t ssid_len, const char *psk, size_t psk_len,
                                     const struct wifi_check_target *t, const struct wifi_check_target *api,
                                     wifi_check_progress_cb progress, uint16_t *detail);

#endif
