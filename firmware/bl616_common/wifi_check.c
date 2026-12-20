/*
 * Credential check (wifi_check.h): scan for the SSID, join with DHCP, resolve and fetch
 * http://connectivitycheck.gstatic.com/generate_204, then leave. Runs on the BL616's own lwIP:
 * wifi_link_local_begin() keeps every received frame here and passes the Wi-Fi manager's events
 * to on_event().
 *
 * A wrong WPA2 key on hardware (tests/test106, 2026-10-30): the connect indication holds 0/0, the
 * SDK's firmware status 33 (no EAPOL 3/4) tells it: wifi_chk_join_failure() reads all three.
 */
#include "wifi_check.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <FreeRTOS.h>
#include <event_groups.h>
#include <semphr.h>
#include <task.h>

#include <lwip/netdb.h>
#include <lwip/priv/tcp_priv.h>
#include <lwip/sockets.h>
#include <lwip/tcpip.h>

#include "net_al.h"
#include "net_al_ext.h"
#include "wifi_mgmr.h"
#include "wifi_mgmr_ext.h"

#include "easyflash.h"

#include "api.h"
#include "crash_rec.h"
#include "metrics.h"
#include "tls_link.h"
#include "wall_clock.h"
#include "wifi_link.h"

#define DBG_TAG "WIFI_CHK"
#include "log.h"

#define EV_READY        (1u << 0)
#define EV_SCANNED      (1u << 1)
#define EV_CONNECTED    (1u << 2)
#define EV_DISCONNECTED (1u << 3)
#define EV_GOT_IP       (1u << 4)
#define EV_IP_TIMEOUT   (1u << 5)

#define READY_MS   10000     /* Wi-Fi manager up (first use in this boot) */
#define SCAN_MS    10000
#define FAST_TU    40        /* per channel: the probed AP answers in ms; the SDK's 220 TU took 2.9 s (test106) */
#define JOIN_MS    25000     /* association and WPA handshake */
#define DHCP_MS    20000
#define TCP_MS     10000     /* connect, then again for the answer */
#define HOLD_POLL_MS 500                 /* a held answer's waiting() asked this often (wifi_check.h) */

static EventGroupHandle_t evg;
static struct wifi_check_link run_link;      /* this run's AP and step times (metrics.c reports them) */
static SemaphoreHandle_t one_run;        /* the BLE check and a presence check-in share the station */

const struct wifi_check_target wifi_check_probe = { WIFI_CHK_PROBE_HOST, "80", WIFI_CHK_PROBE_PATH, 204, NULL, 0 };

static void on_event(int code)
{
    EventBits_t b = 0;

    switch (code) {
        case CODE_WIFI_ON_MGMR_DONE: b = EV_READY; break;
        case CODE_WIFI_ON_SCAN_DONE: b = EV_SCANNED; break;
        case CODE_WIFI_ON_CONNECTED: b = EV_CONNECTED; break;
        case CODE_WIFI_ON_DISCONNECT: b = EV_DISCONNECTED; break;
        case CODE_WIFI_ON_GOT_IP: b = EV_GOT_IP; break;
        case CODE_WIFI_ON_GOT_IP_TIMEOUT: b = EV_IP_TIMEOUT; break;
        default: break;
    }
    if (b)
        (void)xEventGroupSetBits(evg, b);   /* returns the bits, not an error */
}

static EventBits_t wait(EventBits_t bits, uint32_t ms)
{
    return xEventGroupWaitBits(evg, bits, pdTRUE, pdFALSE, pdMS_TO_TICKS(ms)) & bits;
}

struct seen {
    const char *ssid;
    size_t len;
    bool found;
    int8_t rssi;                           /* the strongest AP with the SSID: the join goes to it */
    uint8_t channel;
    uint8_t bssid[6];
};

static void scan_item(void *env, void *arg, wifi_mgmr_scan_item_t *item)
{
    struct seen *s = arg;

    (void)env;
    if (item->ssid_len >= 0 && (size_t)item->ssid_len == s->len && memcmp(item->ssid, s->ssid, s->len) == 0 &&
        (!s->found || item->rssi > s->rssi)) {
        s->found = true;
        s->rssi = item->rssi;
        s->channel = item->channel;
        memcpy(s->bssid, item->bssid, sizeof(s->bssid));
    }
}

static bool ssid_seen(struct seen *s, uint32_t dwell_tu)
{
    wifi_mgmr_scan_params_t sp;

    memset(&sp, 0, sizeof(sp));
    sp.ssid_length = (uint8_t)s->len;      /* probe for it: hidden networks answer too */
    memcpy(sp.ssid_array, s->ssid, s->len);
    sp.duration = dwell_tu;                /* 0: the SDK's default */
    (void)xEventGroupClearBits(evg, EV_SCANNED);   /* the old bits, not an error */
    if (wifi_mgmr_sta_scan(&sp) != 0 || !wait(EV_SCANNED, SCAN_MS))
        LOG_W("scan did not finish, using what the manager has\r\n");
    (void)wifi_mgmr_scan_ap_all(NULL, s, scan_item);   /* always 0 (wifi_mgmr_ext.h) */
    return s->found;
}

/* TCP to the probe host with a deadline (lwIP's blocking connect waits out all SYN retries) */
static int probe_connect(const struct addrinfo *ai)
{
    int fd = lwip_socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0)
        return -1;
    /* blocking, the connect would wait out the SYN retries instead of TCP_MS */
    if (lwip_fcntl(fd, F_SETFL, O_NONBLOCK) != 0 ||
        (lwip_connect(fd, ai->ai_addr, ai->ai_addrlen) != 0 && errno != EINPROGRESS)) {
        (void)lwip_close(fd);           /* dropped: nothing to do on a close error */
        return -1;
    }
    fd_set w;
    FD_ZERO(&w);
    FD_SET(fd, &w);
    struct timeval tv = { TCP_MS / 1000, 0 };
    int err = 0;
    socklen_t len = sizeof(err);
    if (lwip_select(fd + 1, NULL, &w, NULL, &tv) != 1 || lwip_getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &len) != 0 ||
        err != 0) {
        (void)lwip_close(fd);           /* dropped: nothing to do on a close error */
        return -1;
    }
    /* without them a recv would return at once (still non-blocking) or never (no timeout) */
    struct timeval io = { TCP_MS / 1000, 0 };
    if (lwip_fcntl(fd, F_SETFL, 0) != 0 || lwip_setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &io, sizeof(io)) != 0 ||
        lwip_setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &io, sizeof(io)) != 0) {
        (void)lwip_close(fd);           /* dropped: nothing to do on a close error */
        return -1;
    }
    return fd;
}

const struct wifi_check_link *wifi_check_last_link(void)
{
    if (run_link.rssi == 0 && run_link.channel != 0) {   /* a join without a scan (the remembered AP) has none yet, and
                                                          * the radio reads 0 until the AP's first beacon after the
                                                          * join (~0.1 s apart): read when asked for, which is when
                                                          * the check-in's form is written, after the TLS handshake */
        int rssi;
        if (wifi_mgmr_sta_rssi_get(&rssi) == 0 && rssi < 0)
            run_link.rssi = (int8_t)rssi;
    }
    return &run_link;
}

#define AP_KEY       "wifi_ap"
#define HINT_JOIN_MS 3000                /* a join at the remembered AP takes 0.2-0.5 s; then the scan, the old way */

bool wifi_check_ap_recall(const char *ssid, size_t ssid_len, struct wifi_check_ap *ap)
{
    return ef_get_env_blob(AP_KEY, ap, sizeof(*ap), NULL) == sizeof(*ap) && ap->channel >= 1 && ap->channel <= 14 &&
           ap->ssid_len == ssid_len && memcmp(ap->ssid, ssid, ssid_len) == 0;
}

void wifi_check_ap_remember(const struct wifi_check_ap *ap)
{
    struct wifi_check_ap old;
    if (ef_get_env_blob(AP_KEY, &old, sizeof(old), NULL) == sizeof(old) && memcmp(&old, ap, sizeof(*ap)) == 0)
        return;                          /* the same AP: no flash write */
    if (ef_set_env_blob(AP_KEY, ap, sizeof(*ap)) != EF_NO_ERR)
        LOG_W("remembered AP not stored\r\n");
}

/* every answer of the LEAKCAM server carries its time, X-Time: <unix s> (DESIGN.md 5.3.12: no NTP): the wall clock set
 * from the last verified exchange only (the mTLS session to the server: never a plain answer, which anyone could
 * forge, DESIGN.md 5.3.12 design decision) */
static void take_time(const char *headers)
{
    const char *p = strstr(headers, "\r\nX-Time: ");
    long v = p ? strtol(p + 10, NULL, 10) : 0;
    if (v > 1700000000L)
        wall_clock_set((uint32_t)v);
}

/* the LEAKCAM server's port: mTLS (tls_link.h); anything else (the connectivity probe) plain */
static bool tls_target(const struct wifi_check_target *t)
{
    return strcmp(t->port, api_port()) == 0 && strcmp(t->host, api_host()) == 0;
}

static bool tls_on;                      /* this request's session (one request at a time) */

static int io_send(int fd, const void *b, size_t n)
{
    return tls_on ? tls_link_send(b, n) : lwip_send(fd, b, n, 0);
}

static int io_recv(int fd, void *b, size_t n)
{
    return tls_on ? tls_link_recv(b, n) : lwip_recv(fd, b, n, 0);
}

static enum wifi_check_state internet(const struct wifi_check_target *t, uint16_t *detail)
{
    struct addrinfo hints, *ai = NULL;
    static char req[1024];               /* the headers (~150 B) + the largest form (the check-in's, 768 B below); static:
                                          * one run at a time */
    static char buf[640];                /* the headers + an upgrade offer's body (~190 B, tests/test130) */
    int n = 0, want = (int)sizeof(buf) - 1;   /* the headers (X-Time) and a short answer's body */
    int rl;

    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (lwip_getaddrinfo(t->host, t->port, &hints, &ai) != 0 || ai == NULL)
        return WIFI_CHK_NO_DNS;
    int fd = probe_connect(ai);
    lwip_freeaddrinfo(ai);
    if (fd < 0)
        return WIFI_CHK_NO_INTERNET;
    tls_on = tls_target(t);
    if (tls_on && !tls_link_start(fd)) {
        tls_on = false;
        (void)lwip_close(fd);            /* no session: nothing goes out plain to the server */
        return WIFI_CHK_NO_INTERNET;
    }
    /* the request is written here, with the session up, not before the connect: a join without a scan (the remembered
     * AP) has no signal reading until the AP's first beacon after the join (~0.1 s apart), and written right after
     * DHCP the form carried rssi=0 (the feeder's check-ins of 2026-12-15); the connect and the TLS handshake are
     * longer than a beacon period */
    /* the check-in's form: the metrics (433 B on 2026-11-12, metrics.h) + ssid (32 B, url-encoded up to 96) + the
     * image's version (36 B, up to 108): ~650 B at worst. 512 B overflowed into vAssertCalled() for a long or non-ASCII
     * network name (test136 2026-11-12: 433 B + the prefix past 512) */
    static char form[768];
    const char *post = t->post;
    if (t->form) {
        if (t->form(form, sizeof(form)) >= sizeof(form))
            vAssertCalled();             /* metrics over the room: a build-time mistake */
        post = form;
    }
    /* the body goes out on its own, not through req: a piece of the K230's console text is 2 KB (klog.h) */
    size_t pl = post ? strlen(post) : 0;
    if (post)                            /* a form (the crash record, the check-in: api.c) */
        rl = snprintf(req, sizeof(req), "POST %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n"
                      "Content-Type: application/x-www-form-urlencoded\r\nContent-Length: %u\r\n\r\n",
                      t->path, t->host, (unsigned)pl);
    else
        rl = snprintf(req, sizeof(req), "GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n", t->path,
                      t->host);
    if (rl < 0 || rl >= (int)sizeof(req))
        vAssertCalled();                 /* a target too long for the request: a build-time mistake */
    int sink_status = -1;
    bool streamed = false, held = tls_on && t->waiting != NULL, gone = false;
    if (io_send(fd, req, (size_t)rl) == rl && (pl == 0 || io_send(fd, post, pl) == (int)pl)) {
        int k;
        if (held) {                      /* the answer may take the whole wait: short receives, waiting() between them */
            struct timeval io = { 0, HOLD_POLL_MS * 1000 };
            if (lwip_setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &io, sizeof(io)) != 0)
                vAssertCalled();
            tls_link_hold(t->waiting);
        }
        while (n < want && (k = io_recv(fd, buf + n, (size_t)want - (size_t)n)) > 0) {
            n += k;
            buf[n] = 0;
            if ((t->sink || !t->body) && strstr(buf, "\r\n\r\n"))
                break;                   /* the headers are in: the rest goes to the sink, or nobody wants it */
        }
        if (held) {
            tls_link_hold(NULL);
            gone = n == 0 && !t->waiting();   /* given up, not failed */
        }
        if (n > 0 && tls_on)
            take_time(buf);              /* buf is static: only this answer's headers; verified sessions only */
        const char *b = t->sink && n > 0 ? strstr(buf, "\r\n\r\n") : NULL;
        if (b) {
            sink_status = wifi_chk_http_status(buf, (size_t)n);
            if (sink_status == t->expect) {
                b += 4;
                streamed = t->sink((const uint8_t *)b, (size_t)(buf + n - b), t->sink_arg);
                while (streamed && (k = io_recv(fd, buf, sizeof(buf))) > 0)   /* buf reused: status taken */
                    streamed = t->sink((const uint8_t *)buf, (size_t)k, t->sink_arg);
            }
        }
    }
    if (tls_on)
        tls_link_end();
    tls_on = false;
    (void)lwip_close(fd);               /* the answer is read: a close error changes nothing */
    if (t->sink) {                       /* the sink checks the length and the checksum itself */
        if (sink_status == t->expect)
            return streamed ? WIFI_CHK_INTERNET : WIFI_CHK_NO_INTERNET;
        *detail = sink_status < 0 ? 0 : (uint16_t)sink_status;
        return n == 0 ? WIFI_CHK_NO_INTERNET : WIFI_CHK_CAPTIVE;
    }
    if (gone) {
        if (t->body)
            t->body[0] = 0;
        return WIFI_CHK_INTERNET;
    }
    if (n == 0)
        return WIFI_CHK_NO_INTERNET;
    int status = wifi_chk_http_status(buf, (size_t)n);
    if (status == t->expect) {
        if (t->body) {
            buf[n] = 0;
            const char *b = strstr(buf, "\r\n\r\n");
            snprintf(t->body, t->body_cap, "%s", b ? b + 4 : "");
        }
        return WIFI_CHK_INTERNET;
    }
    *detail = status < 0 ? 0 : (uint16_t)status;
    return WIFI_CHK_CAPTIVE;
}

/* a kept crash record to the server, while the link is up; cleared only on the server's 200 (a lost answer: sent
 * again next time, the server keeps one per build and count) */
static void send_crash(void)
{
    static char path[API_PATH_CAP], form[API_CRASH_FORM_CAP];
    struct wifi_check_target c;
    uint32_t count;
    uint16_t d;

    if (api_crash_target(&c, path, form, &count) && internet(&c, &d) == WIFI_CHK_INTERNET)
        crash_rec_sent(count);
}

/* the BL616's own TCP connections end with the network: the server closes first (Connection: close), so our close
 * leaves the connection in LAST_ACK with its FIN (and TLS close_notify) waiting for an ACK that never comes once the
 * station leaves; each held ~2.4 KB of the 6 KB lwIP heap (lwipopts_user.h) for a minute or more, and the next
 * check-in's TLS hello found no memory ("tls: send 225 B: errno 11", state 0x15; 3 in a row = the setup firmware:
 * tests/test148 2026-11-13). Aborted here, while still joined: a RST tells the server, the memory is free at once */
static void drop_tcp(void)
{
    LOCK_TCPIP_CORE();
    while (tcp_active_pcbs)
        tcp_abort(tcp_active_pcbs);
    UNLOCK_TCPIP_CORE();
}

/* false if the station stayed busy (wifi_link_sta_leave()): no connect then, it would never return */
static bool leave(void)
{
    drop_tcp();
    net_al_ext_dhcp_disconnect();          /* the lease must not outlive the check: the K230 uses the same MAC */
    return wifi_link_sta_leave();          /* for its own DHCP later */
}

/* the GOT_IP event, or the address itself: for a second check in the same boot the SDK bound the lease and sent no
 * GOT_IP, and the check waited out DHCP_MS to report "no address" (tests/test106, 2026-10-30). The address is 0 here
 * until this join's DHCP: the last check's leave released it */
static bool got_address(void)
{
    uint32_t ip, mask, gw, dns;

    for (uint32_t ms = 0; ms < DHCP_MS; ms += 50) {
        EventBits_t b = wait(EV_GOT_IP | EV_IP_TIMEOUT | EV_DISCONNECTED, 50);
        if (b)
            return b & EV_GOT_IP;
        if (wifi_sta_ip4_addr_get(&ip, &mask, &gw, &dns) == 0 && ip != 0)
            return true;
    }
    return false;
}

enum wifi_check_state wifi_check_run(const char *ssid, size_t ssid_len, const char *psk, size_t psk_len,
                                     const struct wifi_check_target *t, const struct wifi_check_target *api,
                                     wifi_check_progress_cb progress, uint16_t *detail)
{
    static StaticEventGroup_t evg_mem;
    static StaticSemaphore_t one_run_mem;
    wifi_mgmr_sta_connect_params_t p;
    enum wifi_check_state st;

    taskENTER_CRITICAL();                  /* static: no allocation, so safe here; two first callers race */
    if (evg == NULL) {
        evg = xEventGroupCreateStatic(&evg_mem);
        one_run = xSemaphoreCreateMutexStatic(&one_run_mem);
    }
    taskEXIT_CRITICAL();
    if (evg == NULL || one_run == NULL || xSemaphoreTake(one_run, portMAX_DELAY) != pdTRUE)
        vAssertCalled();
    /* the radio is always granted to a check (BLE first): a K230 session using it hears a link loss and gets it back
     * at the release */
    if (!wifi_link_claim(WIFI_OWNER_CHECK))
        vAssertCalled();
    *detail = 0;
    (void)xEventGroupClearBits(evg, 0xFF);   /* the old bits, not an error */
    memset(&run_link, 0, sizeof(run_link));
    uint32_t t0 = (uint32_t)xTaskGetTickCount();
    progress(WIFI_CHK_JOINING, 0);
    wifi_link_local_begin(on_event);
    if (!wait(EV_READY, READY_MS)) {
        st = WIFI_CHK_JOIN_FAILED;
        goto out;
    }
    if (!leave()) {                        /* a K230 session may have left it joined, or retrying a network */
        st = WIFI_CHK_BUSY;
        goto out;
    }

    struct seen s = { ssid, ssid_len, false, 0, 0, { 0 } };
    struct wifi_check_ap ap;
    bool hinted = ssid_len <= sizeof(ap.ssid) && wifi_check_ap_recall(ssid, ssid_len, &ap);   /* no scan (wifi_check.h) */
    EventBits_t b;
    if (hinted) {
        s.found = true;
        s.channel = ap.channel;
        memcpy(s.bssid, ap.bssid, sizeof(s.bssid));
    }
join:
    if (!hinted && !ssid_seen(&s, FAST_TU) && !ssid_seen(&s, 0)) {   /* the full dwell before "not seen" */
        st = WIFI_CHK_NOT_FOUND;
        goto out;
    }
    run_link.rssi = s.rssi;
    run_link.channel = s.channel;
    run_link.scan_ms = (uint32_t)xTaskGetTickCount() - t0;   /* 1 ms ticks (FreeRTOSConfig.h); no scan: the radio's
                                                              * start alone */
    memset(&p, 0, sizeof(p));
    memcpy(p.ssid, ssid, ssid_len);
    p.ssid_len = (uint8_t)ssid_len;
    memcpy(p.key, psk, psk_len);
    p.key_len = (uint8_t)psk_len;
    p.pmf_cfg = 1;
    p.use_dhcp = 1;                        /* the MAC is ours for now: a K230 session waits (wifi_link.c) */
    p.dhcp_timeout_event_only = 1;         /* a DHCP timeout is a result, not a reason to rejoin */
    /* the AP this scan found, as wifi_link.c's remembered join: without it the supplicant scanned every channel a
     * second time, 2.9 s of the user's wait (tests/test106, 2026-10-30) */
    p.freq1 = (uint16_t)(s.channel == 14 ? 2484 : 2407 + 5 * s.channel);
    snprintf(p.bssid_str, sizeof(p.bssid_str), "%02X:%02X:%02X:%02X:%02X:%02X", s.bssid[0], s.bssid[1], s.bssid[2],
             s.bssid[3], s.bssid[4], s.bssid[5]);   /* the SDK wants it upper case */
    p.quick_connect = 1;
    (void)xEventGroupClearBits(evg, EV_CONNECTED | EV_DISCONNECTED | EV_GOT_IP | EV_IP_TIMEOUT);   /* the old bits */
    if (wifi_mgmr_sta_connect(&p) != 0) {
        st = WIFI_CHK_JOIN_FAILED;
        goto out;
    }
    b = wait(EV_CONNECTED | EV_DISCONNECTED, hinted ? HINT_JOIN_MS : JOIN_MS);
    if (!(b & EV_CONNECTED) && hinted) {   /* the remembered AP did not take it (gone, moved, a new key): the old way */
        LOG_I("no join on the remembered AP (channel %u): scanning\r\n", s.channel);
        hinted = false;
        s.found = false;
        if (!leave()) {
            st = WIFI_CHK_BUSY;
            goto out;
        }
        goto join;
    }
    run_link.join_ms = (uint32_t)xTaskGetTickCount() - t0 - run_link.scan_ms;
    if (b & EV_CONNECTED) {                /* for the next join, the bridge's too */
        memset(&ap, 0, sizeof(ap));
        ap.channel = s.channel;
        memcpy(ap.bssid, s.bssid, sizeof(ap.bssid));
        ap.ssid_len = (uint8_t)ssid_len;
        memcpy(ap.ssid, ssid, ssid_len <= sizeof(ap.ssid) ? ssid_len : sizeof(ap.ssid));
        if (ssid_len <= sizeof(ap.ssid))
            wifi_check_ap_remember(&ap);
    }
    if (!(b & EV_CONNECTED)) {
        wifi_mgmr_connect_ind_stat_info_t info;
        memset(&info, 0, sizeof(info));
        (void)wifi_mgmr_sta_connect_ind_stat_get(&info);   /* zeroed above: a failed read gives 0/0 */
        uint16_t fw = wifi_mgmr_sta_info_status_code_get();
        st = wifi_chk_join_failure(fw, info.status_code, info.reason_code, detail);
        LOG_I("join failed: fw %u status %u reason %u\r\n", fw, info.status_code, info.reason_code);
        goto out;
    }

    progress(WIFI_CHK_ADDRESS, 0);
    if (!got_address()) {
        st = WIFI_CHK_NO_ADDRESS;
        goto out;
    }
    run_link.dhcp_ms = (uint32_t)xTaskGetTickCount() - t0 - run_link.scan_ms - run_link.join_ms;
    progress(WIFI_CHK_INTERNET, 0);
    st = internet(t, detail);
    if (st == WIFI_CHK_INTERNET && api != NULL && internet(api, detail) != WIFI_CHK_INTERNET)
        st = WIFI_CHK_NO_API;                  /* the internet works: the API's own failure (detail its status, 0 none) */
    if (st == WIFI_CHK_INTERNET && (api != NULL || t->api))
        send_crash();                      /* the first contact with the API sends a kept record (DESIGN.md 5.3.3) */
    if (st == WIFI_CHK_INTERNET && t->extra) {   /* what else waits for this link (wifi_check.h) */
        struct wifi_check_target x;
        uint16_t d;
        int last = -1, k = 0;
        while (k++ < WIFI_CHK_EXTRA_MAX && t->extra(&x, last))
            last = internet(&x, &d) == WIFI_CHK_INTERNET;
        if (k > WIFI_CHK_EXTRA_MAX)
            (void)t->extra(NULL, last);    /* the last one's result: nothing more is asked */
    }

out:
    if (api != NULL || t->api)
        metrics_checkin(st == WIFI_CHK_INTERNET);   /* the counters it reported start again, or a failure counts */
    LOG_I("check of \"%.*s\": state 0x%02x detail %u\r\n", (int)ssid_len, ssid, st, *detail);
    if (!leave())                          /* the next check answers WIFI_CHK_BUSY, a K230 join reports FAILED */
        LOG_W("station stayed busy after the check\r\n");
    wifi_link_local_end();
    wifi_link_release(WIFI_OWNER_CHECK);
    if (xSemaphoreGive(one_run) != pdTRUE)
        vAssertCalled();
    return st;
}
