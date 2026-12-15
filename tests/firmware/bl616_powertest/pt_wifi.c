/*
 * test100 step 1: the BL616's radio alone, no SDIO, no K230 - the antenna and the RF before the bridge is built on it.
 *
 *   pt_wifi scan                  every AP heard: SSID, channel, RSSI, auth, BSSID; time to the result
 *   pt_wifi join <ssid> [psk]     associate + WPA, then DHCP on the BL616's own lwIP; each step timed
 *   pt_wifi status                joined?, RSSI, channel, IP / gateway / DNS
 *   pt_wifi leave                 DHCP lease released, disconnected
 *   pt_wifi net [host]            DNS, TCP connect, GET /generate_204 (the product's internet check), each timed
 *   pt_wifi bridge                step 2: the product's NetHub bridge over SDIO for the K230 (rails on first: pt_on)
 *   pt_wifi link                  the bridge's association (SSID, channel), without taking the radio (test040)
 *   pt_wifi join <ssid> <psk> quick | remembered  2026-10-25: quick scan (first AP with the SSID) / the last AP's
 *                                 channel + BSSID, no scan
 *   pt_wifi join <ssid> <psk> auto | nodhcp    experiments of 2026-10-24 (tests/test100 Obstacles): autoconnect on
 *                                 before the connect, or join as the bridge does (use_dhcp 0); both cleared the
 *                                 Wi-Fi stack itself, the hang was IDLE starvation
 *   pt_poll <n> <s> (main.c)      2026-10-25: the BL616-only server check as a duty cycle: radio, remembered-AP join,
 *                                 DHCP, internet check, HBN <s>, n times; pt_poll alone prints the mean times
 *   pt_trace [clear | counts]     wifi_link.c's breadcrumbs, kept across a reset; counts: every code since boot (the
 *                                 loop runners judge the bridge by them, not by the interleaving K230 console)
 *
 * The radio is the product's: RF parameters as main.c radio_init(), then firmware/bl616_full/wifi_link.c owns lwIP and the
 * Wi-Fi task (wifi_link_local_begin(): the BL616 alone, as the product's credential check; wifi_link_start(): the
 * bridge), so step 1 and step 2 run the code the product ships; the manager answers once CODE_WIFI_ON_MGMR_DONE came. The join and the
 * DHCP follow wifi_check.c (the product's credential check), which this step proves on hardware first. Later steps
 * (TCP, the NetHub bridge to the K230) are added here one by one, each after the previous one passed.
 */
#include "tests.h"

#if PT_TEST_WIFI
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <FreeRTOS.h>
#include <event_groups.h>
#include <task.h>

#include <lwip/ip4_addr.h>
#include <lwip/netdb.h>
#include <lwip/sockets.h>

#include "bflb_mtimer.h"
#include "easyflash.h"
#include "bflb_boot2.h"
#include "net_al.h"
#include "net_al_ext.h"
#include "rfparam_adapter.h"
#include "shell.h"
#include "wifi_mgmr.h"
#include "wifi_mgmr_ext.h"
#include "../../../firmware/bl616_setup/ble_pairing.h"

/* easyflash once per boot: a second easyflash_init() re-inits littlefs and can leave it unusable (EF 7, 2026-10-25) */
static EfErrCode ef_once(void)
{
    static bool done;
    static EfErrCode r;
    if (!done) {
        /* the partition table first, as the product's radio_init(): without it littlefs found no PSM partition and
         * easyflash never worked here (EF 7). bflb_mtd_init() drops its result: fail fast instead */
        if (bflb_boot2_init() != 0)
            vAssertCalled();
        r = easyflash_init();
        done = true;
    }
    return r;
}

/* RF parameters once per boot, as the product's radio_init(): shared by pt_wifi and pt_ble (BLE and Wi-Fi) */
bool pt_radio_init(void)
{
    static bool rf_ready;
    if (!rf_ready) {
        ef_once();                          /* rfparam reads its calibration through the partition table */
        if (rfparam_init(0, NULL, 0) != 0) {
            printf("radio: RF init failed\r\n");
            return false;
        }
        rf_ready = true;
    }
    return true;
}

int pt_ef_once(void)
{
    return (int)ef_once();
}

#include "wifi_ctrl_proto.h"
#include "wifi_link.h"

#define EV_READY        (1u << 0)
#define EV_SCANNED      (1u << 1)
#define EV_CONNECTED    (1u << 2)
#define EV_DISCONNECTED (1u << 3)
#define EV_GOT_IP       (1u << 4)
#define EV_IP_TIMEOUT   (1u << 5)

#define READY_MS 10000
#define SCAN_MS  10000
#define JOIN_MS  25000
#define DHCP_MS  20000
#define LEAVE_MS 3000
#define TCP_MS   10000
#define NET_HOST "connectivitycheck.gstatic.com"   /* wifi_check.h WIFI_CHK_PROBE_HOST */

static EventGroupHandle_t evg;
static bool up;
static bool bridged;             /* pt_wifi bridge ran: the K230 owns the radio until the rails go off */
static uint32_t up_ms;              /* bring-up time of this boot's first use */

/* the Wi-Fi manager's events while the BL616 has the radio (wifi_link.c passes them on; it starts the manager) */
static void wifi_event(int code)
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
        xEventGroupSetBits(evg, b);
}

static EventBits_t wait(EventBits_t bits, uint32_t ms)
{
    return xEventGroupWaitBits(evg, bits, pdTRUE, pdFALSE, pdMS_TO_TICKS(ms)) & bits;
}

/* first use in this boot: RF parameters, then wifi_link.c brings up lwIP and the Wi-Fi task; false if the manager did
 * not come up */
static bool bring_up(void)
{
    if (up)
        return true;
    uint64_t t0 = bflb_mtimer_get_time_ms();
    if (!evg)
        evg = xEventGroupCreate();
    if (!pt_radio_init())
        return false;
    if (bridged) {
        printf("pt_wifi: the bridge has the radio until the rails go off (pt_off)\r\n");
        return false;
    }
    wifi_link_claim(WIFI_OWNER_CHECK);      /* always granted (BLE first, wifi_link.c) */
    wifi_link_local_begin(wifi_event);
    if (!wait(EV_READY, READY_MS)) {
        printf("pt_wifi: the Wi-Fi manager did not come up in %u ms\r\n", READY_MS);
        return false;
    }
    up = true;
    up_ms = (uint32_t)(bflb_mtimer_get_time_ms() - t0);
    printf("pt_wifi: radio up in %lu ms (RF params, lwIP, Wi-Fi task, manager)\r\n", (unsigned long)up_ms);
    return true;
}

static const char *auth_name(uint8_t a)
{
    switch (a) {
        case WIFI_EVENT_BEACON_IND_AUTH_OPEN: return "open";
        case WIFI_EVENT_BEACON_IND_AUTH_WEP: return "WEP";
        case WIFI_EVENT_BEACON_IND_AUTH_WPA_PSK: return "WPA";
        case WIFI_EVENT_BEACON_IND_AUTH_WPA2_PSK: return "WPA2";
        case WIFI_EVENT_BEACON_IND_AUTH_WPA_WPA2_PSK: return "WPA/WPA2";
        case WIFI_EVENT_BEACON_IND_AUTH_WPA3_SAE: return "WPA3";
        case WIFI_EVENT_BEACON_IND_AUTH_WPA2_PSK_WPA3_SAE: return "WPA2/WPA3";
        default: return "?";
    }
}

static void scan_item(void *env, void *arg, wifi_mgmr_scan_item_t *it)
{
    unsigned *n = arg;

    (void)env;
    (*n)++;
    printf("  %-32.*s ch %2u  %4d dBm  %-9s %02x:%02x:%02x:%02x:%02x:%02x\r\n", it->ssid_len < 0 ? 0 : it->ssid_len,
           it->ssid, it->channel, it->rssi, auth_name(it->auth), it->bssid[0], it->bssid[1], it->bssid[2],
           it->bssid[3], it->bssid[4], it->bssid[5]);
}

static void do_scan(void)
{
    wifi_mgmr_scan_params_t sp;
    unsigned n = 0;

    memset(&sp, 0, sizeof(sp));
    uint64_t t0 = bflb_mtimer_get_time_ms();
    xEventGroupClearBits(evg, EV_SCANNED);
    if (wifi_mgmr_sta_scan(&sp) != 0 || !wait(EV_SCANNED, SCAN_MS))
        printf("pt_wifi scan: did not finish in %u ms, listing what the manager has\r\n", SCAN_MS);
    uint32_t ms = (uint32_t)(bflb_mtimer_get_time_ms() - t0);
    wifi_mgmr_scan_ap_all(NULL, &n, scan_item);
    printf("pt_wifi scan: %u APs in %lu ms\r\n", n, (unsigned long)ms);
}

static void print_ip(void)
{
    uint32_t a = 0, m = 0, g = 0, d = 0;
    wifi_sta_ip4_addr_get(&a, &m, &g, &d);
    printf("  ip %s", ip4addr_ntoa((const ip4_addr_t *)&a));
    printf("  mask %s", ip4addr_ntoa((const ip4_addr_t *)&m));
    printf("  gw %s", ip4addr_ntoa((const ip4_addr_t *)&g));
    printf("  dns %s\r\n", ip4addr_ntoa((const ip4_addr_t *)&d));
}

static bool nodhcp;                     /* test100: join as the bridge does (use_dhcp 0, leave without the DHCP step) */
static uint8_t last_bssid[6], last_ch;  /* the AP of the last join: "fast" connects to it without a scan */

enum join_mode { JOIN_FULL, JOIN_QUICK, JOIN_FAST };
static uint32_t assoc_ms, dhcp_ms, net_ms;  /* the last join's and internet check's times (pt_poll) */

static bool do_join(const char *ssid, const char *psk, bool autoconn, enum join_mode mode)
{
    wifi_mgmr_sta_connect_params_t p;
    size_t sl = strlen(ssid), pl = psk ? strlen(psk) : 0;

    if (sl > sizeof(p.ssid) || pl > sizeof(p.key)) {
        printf("pt_wifi join: SSID or key too long\r\n");
        return false;
    }
    memset(&p, 0, sizeof(p));
    memcpy(p.ssid, ssid, sl);
    p.ssid_len = (uint8_t)sl;
    memcpy(p.key, psk, pl);
    p.key_len = (uint8_t)pl;
    p.pmf_cfg = 1;
    p.use_dhcp = nodhcp ? 0 : 1;
    p.dhcp_timeout_event_only = 1;
    /* test100 (2026-10-25): the connect's own scan of every channel is ~3 s of a 4 s join. quick: stop at the first
     * AP with the SSID; fast: the last AP's channel and BSSID, no scan */
    if (mode == JOIN_FAST && last_ch) {
        p.freq1 = (uint16_t)(last_ch == 14 ? 2484 : 2407 + 5 * last_ch);
        snprintf(p.bssid_str, sizeof(p.bssid_str), "%02X:%02X:%02X:%02X:%02X:%02X", last_bssid[0], last_bssid[1],
                 last_bssid[2], last_bssid[3], last_bssid[4], last_bssid[5]);
        p.quick_connect = 1;
    } else if (mode != JOIN_FULL) {
        p.scan_mode = 1;
    }
    xEventGroupClearBits(evg, EV_CONNECTED | EV_DISCONNECTED | EV_GOT_IP | EV_IP_TIMEOUT);
    uint64_t t0 = bflb_mtimer_get_time_ms();
    if (autoconn)                           /* as the bridge's join() does (test100: does it hang a later connect?) */
        wifi_mgmr_sta_autoconnect_enable();
    if (wifi_mgmr_sta_connect(&p) != 0) {
        printf("pt_wifi join: the manager refused the request\r\n");
        return false;
    }
    EventBits_t b = wait(EV_CONNECTED | EV_DISCONNECTED, JOIN_MS);
    uint64_t t1 = bflb_mtimer_get_time_ms();
    if (!(b & EV_CONNECTED)) {
        wifi_mgmr_connect_ind_stat_info_t info;
        memset(&info, 0, sizeof(info));
        wifi_mgmr_sta_connect_ind_stat_get(&info);
        printf("pt_wifi join: not associated after %lu ms (status %u reason %u)\r\n", (unsigned long)(t1 - t0),
               info.status_code, info.reason_code);
        return false;
    }
    assoc_ms = (uint32_t)(t1 - t0);
    printf("pt_wifi join: associated + WPA in %lu ms (%s)\r\n", (unsigned long)(t1 - t0),
           mode == JOIN_FAST && last_ch ? "remembered AP: its channel + BSSID" : mode != JOIN_FULL ? "quick scan" : "full scan");
    {
        wifi_mgmr_connect_ind_stat_info_t info;
        memset(&info, 0, sizeof(info));
        if (wifi_mgmr_sta_connect_ind_stat_get(&info) == 0)
            memcpy(last_bssid, info.bssid, sizeof(last_bssid));
        wifi_mgmr_sta_channel_get(&last_ch);
    }
    if (nodhcp) {
        printf("pt_wifi join: DHCP skipped (nodhcp)\r\n");
        return true;
    }
    b = wait(EV_GOT_IP | EV_IP_TIMEOUT | EV_DISCONNECTED, DHCP_MS);
    uint64_t t2 = bflb_mtimer_get_time_ms();
    if (!(b & EV_GOT_IP)) {
        printf("pt_wifi join: no DHCP address after %lu ms\r\n", (unsigned long)(t2 - t1));
        return false;
    }
    int rssi = 0;
    uint8_t ch = 0;
    wifi_mgmr_sta_rssi_get(&rssi);
    wifi_mgmr_sta_channel_get(&ch);
    printf("pt_wifi join: DHCP in %lu ms; join to address %lu ms; RSSI %d dBm, channel %u\r\n",
           (unsigned long)(t2 - t1), (unsigned long)(t2 - t0), rssi, ch);
    print_ip();
    dhcp_ms = (uint32_t)(t2 - t1);
    return true;
}

static void do_status(void)
{
    int rssi = 0;
    uint8_t ch = 0;

    if (!wifi_mgmr_sta_state_get()) {
        printf("pt_wifi status: not joined (radio up %s)\r\n", up ? "yes" : "no");
        return;
    }
    wifi_mgmr_sta_rssi_get(&rssi);
    wifi_mgmr_sta_channel_get(&ch);
    printf("pt_wifi status: joined, RSSI %d dBm, channel %u\r\n", rssi, ch);
    print_ip();
}

static void do_leave(void)
{
    xEventGroupClearBits(evg, EV_DISCONNECTED);
    if (!nodhcp)
        net_al_ext_dhcp_disconnect();
    wifi_mgmr_sta_autoconnect_disable();
    if (wifi_sta_disconnect() == 0 && wait(EV_DISCONNECTED, LEAVE_MS))
        printf("pt_wifi leave: disconnected\r\n");
    else
        printf("pt_wifi leave: no disconnect event in %u ms\r\n", LEAVE_MS);
}

/* step 1c: the product's internet check (wifi_check.c internet()), each part timed */
static bool do_net(const char *host)
{
    struct addrinfo hints, *ai = NULL;
    char req[160], buf[64];
    int n = 0, k;

    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    uint64_t t0 = bflb_mtimer_get_time_ms();
    if (lwip_getaddrinfo(host, "80", &hints, &ai) != 0 || ai == NULL) {
        printf("pt_wifi net: DNS for %s failed after %lu ms\r\n", host, (unsigned long)(bflb_mtimer_get_time_ms() - t0));
        return false;
    }
    uint64_t t1 = bflb_mtimer_get_time_ms();
    printf("pt_wifi net: DNS %s -> %s in %lu ms\r\n", host,
           ip4addr_ntoa((const ip4_addr_t *)&((struct sockaddr_in *)ai->ai_addr)->sin_addr), (unsigned long)(t1 - t0));
    int fd = lwip_socket(AF_INET, SOCK_STREAM, 0);
    struct timeval tv = { TCP_MS / 1000, 0 };
    lwip_setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    lwip_setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    int c = lwip_connect(fd, ai->ai_addr, ai->ai_addrlen);
    lwip_freeaddrinfo(ai);
    uint64_t t2 = bflb_mtimer_get_time_ms();
    if (c != 0) {
        printf("pt_wifi net: TCP connect failed after %lu ms\r\n", (unsigned long)(t2 - t1));
        lwip_close(fd);
        return false;
    }
    printf("pt_wifi net: TCP connect in %lu ms\r\n", (unsigned long)(t2 - t1));
    snprintf(req, sizeof(req), "GET /generate_204 HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n", host);
    lwip_send(fd, req, strlen(req), 0);
    while (n < 12 && (k = lwip_recv(fd, buf + n, sizeof(buf) - 1 - (size_t)n, 0)) > 0)
        n += k;
    lwip_close(fd);
    uint64_t t3 = bflb_mtimer_get_time_ms();
    buf[n] = 0;
    char *eol = strchr(buf, '\r');
    if (eol)
        *eol = 0;
    printf("pt_wifi net: answer \"%s\" in %lu ms; DNS to answer %lu ms\r\n", n ? buf : "(none)",
           (unsigned long)(t3 - t2), (unsigned long)(t3 - t0));
    net_ms = (uint32_t)(t3 - t0);
    return n > 0;
}

/* test100 (2026-10-25): the BL616-only server check, one cycle per RTC wake (pt_poll, main.c): radio up, the stored
 * credentials joined at the remembered AP (the "wifi_ap" blob, same layout as wifi_check.h's struct wifi_check_ap; a quick
 * scan when none, then stored), DHCP on the BL616's lwIP, and the internet check standing in for the server's "is
 * anyone asking for a stream?". t[]: radio up, association + WPA, DHCP, DNS + TCP + HTTP (ms) */
bool pt_wifi_poll_cycle(uint32_t t[4])
{
    struct { uint8_t channel; uint8_t bssid[6]; uint8_t ssid_len; char ssid[WCP_SSID_MAX]; } ap;
    char ssid[WCP_SSID_MAX + 1], psk[WCP_PSK_MAX + 1];

    if (!bring_up())
        return false;
    t[0] = up_ms;
    size_t sl = ef_get_env_blob("wifi_ssid", ssid, WCP_SSID_MAX, NULL);
    size_t pl = ef_get_env_blob("wifi_psk", psk, WCP_PSK_MAX, NULL);
    ssid[sl] = 0;
    psk[pl] = 0;
    if (!sl) {
        printf("pt_poll: no stored credentials (pt_wifi store)\r\n");
        return false;
    }
    bool known = ef_get_env_blob("wifi_ap", &ap, sizeof(ap), NULL) == sizeof(ap) && ap.ssid_len == sl &&
                 !memcmp(ap.ssid, ssid, sl) && ap.channel >= 1 && ap.channel <= 14;
    if (known) {
        last_ch = ap.channel;
        memcpy(last_bssid, ap.bssid, sizeof(last_bssid));
    }
    nodhcp = false;
    if (!do_join(ssid, psk, false, known ? JOIN_FAST : JOIN_QUICK))
        return false;
    if (!known) {
        memset(&ap, 0, sizeof(ap));
        ap.channel = last_ch;
        memcpy(ap.bssid, last_bssid, sizeof(ap.bssid));
        ap.ssid_len = (uint8_t)sl;
        memcpy(ap.ssid, ssid, sl);
        ef_set_env_blob("wifi_ap", &ap, sizeof(ap));
    }
    t[1] = assoc_ms;
    t[2] = dhcp_ms;
    bool ok = do_net(NET_HOST);
    t[3] = net_ms;
    return ok;
}


/* wifi_link.c's breadcrumbs (wl_trace) in HBN RAM: they survive the watchdog reset of a hang; pt_trace prints them.
 * Own marks: 0x01 bridge start, 0x02 started, 0x03 bridge stopped (rails off). */
#define TRACE_N     32
#define TRACE_MAGIC 0x57544c31u            /* "WTL1" */
static struct {
    uint32_t magic, n;
    struct {
        uint32_t ms;
        uint8_t code;
    } e[TRACE_N];
} trace __attribute__((section(".hbn_noinit")));

static uint32_t trace_count[256];        /* per code since boot: loop verdicts without parsing the K230 console */

void wl_trace(uint8_t code)
{
    trace_count[code]++;
    if (trace.magic != TRACE_MAGIC) {
        memset(&trace, 0, sizeof(trace));
        trace.magic = TRACE_MAGIC;
    }
    trace.e[trace.n % TRACE_N].ms = (uint32_t)bflb_mtimer_get_time_ms();
    trace.e[trace.n % TRACE_N].code = code;
    trace.n++;
}

static int cmd_trace(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "counts")) {
        printf("trace counts:");
        for (int i = 0; i < 256; i++)
            if (trace_count[i])
                printf(" %02x=%lu", i, (unsigned long)trace_count[i]);
        printf("\r\n");
        return 0;
    }
    if (argc > 1 && !strcmp(argv[1], "clear")) {
        trace.magic = 0;
        printf("pt_trace: cleared\r\n");
        return 0;
    }
    if (trace.magic != TRACE_MAGIC) {
        printf("pt_trace: empty\r\n");
        return 0;
    }
    uint32_t first = trace.n > TRACE_N ? trace.n - TRACE_N : 0;
    printf("pt_trace: %lu marks, the last %lu (ms since that boot, code):\r\n", (unsigned long)trace.n,
           (unsigned long)(trace.n - first));
    for (uint32_t i = first; i < trace.n; i++)
        printf("  %8lu ms  0x%02x\r\n", (unsigned long)trace.e[i % TRACE_N].ms, trace.e[i % TRACE_N].code);
    return 0;
}
SHELL_CMD_EXPORT_ALIAS(cmd_trace, pt_trace, wifi_link breadcrumbs kept across a reset [clear | counts]);

/* step 2: the K230 takes the radio over the NetHub SDIO bridge (wifi_link_start(); the K230's 3V3 must be up: the
 * SDIO pads' pull-ups sit on it). The K230 then binds the card when it boots (pt_run) and drives Wi-Fi itself. */
static void do_bridge(void)
{
    if (!rails_are_on()) {
        printf("pt_wifi bridge: K230 rails off, pt_on first\r\n");
        return;
    }
    if (!up && !bring_up())             /* RF parameters (once), and the manager up through the local path */
        return;
    if (up) {
        wifi_link_local_end();
        wifi_link_release(WIFI_OWNER_CHECK);
        up = false;                     /* the next scan/join takes the radio back (after the rails went off) */
    }
    if (!wifi_link_claim(WIFI_OWNER_K230)) {
        printf("pt_wifi bridge: radio busy\r\n");
        return;
    }
    uint64_t t0 = bflb_mtimer_get_time_ms();
    trace.magic = 0;                        /* a fresh trace per bridge session */
    wl_trace(0x01);
    int r = wifi_link_start();
    wl_trace(0x02);
    bridged = r == 0;
    printf("pt_wifi bridge: wifi_link_start %d in %lu ms; now pt_run, then on the K230: wifi scan\r\n", r,
           (unsigned long)(bflb_mtimer_get_time_ms() - t0));
    /* test100 (2026-10-25): the product's own join from the stored credentials (join_stored at MGMR_DONE, the
     * remembered AP first): time to associated + WPA */
    while (r == 0 && !wifi_mgmr_sta_state_get() && bflb_mtimer_get_time_ms() - t0 < 10000)
        vTaskDelay(pdMS_TO_TICKS(5));
    if (r == 0)
        printf("pt_wifi bridge: %s %lu ms after wifi_link_start (stored credentials)\r\n",
               wifi_mgmr_sta_state_get() ? "associated + WPA" : "not associated", (unsigned long)(bflb_mtimer_get_time_ms() - t0));
}

/* "the K230 session" here is the bridge: its association, read without taking the radio (test040) */
static void do_link(void)
{
    wifi_mgmr_connect_ind_stat_info_t info;

    memset(&info, 0, sizeof(info));
    printf("pt_wifi link: manager state %d\r\n", wifi_mgmr_sta_state_get_ext());
    printf("pt_wifi link: manager state %d\r\n", wifi_mgmr_sta_state_get_ext());
    if (!bridged)
        printf("pt_wifi link: no bridge\r\n");
    else if (wifi_mgmr_sta_state_get() && wifi_mgmr_sta_connect_ind_stat_get(&info) == 0)
        printf("pt_wifi link: associated \"%.*s\" channel %u\r\n", (int)strnlen(info.ssid, 32), info.ssid,
               (unsigned)info.channel);
    else
        printf("pt_wifi link: not associated\r\n");
}

/* ble_pairing.c: new credentials stored. The product ends a running K230 session and starts a new one on them (main.c
 * END_NEW_WIFI); here the bridge stands in for the session: stopped and started again, so it joins the stored
 * network. From the BLE host or the check's task: the restart runs in a task of its own */
static void rebridge_task(void *arg)
{
    (void)arg;
    uint64_t t0 = bflb_mtimer_get_time_ms();
    wifi_link_stop();
    int r = wifi_link_start();
    while (r == 0 && !wifi_mgmr_sta_state_get() && bflb_mtimer_get_time_ms() - t0 < 10000)
        vTaskDelay(pdMS_TO_TICKS(5));
    printf("pt_wifi bridge: restarted for new credentials (%d), %s %lu ms\r\n", r,
           wifi_mgmr_sta_state_get() ? "associated + WPA" : "not associated", (unsigned long)(bflb_mtimer_get_time_ms() - t0));
    vTaskDelete(NULL);
}

void ble_credentials_stored(void)
{
    wifi_link_credentials_changed();
    if (bridged)
        xTaskCreate(rebridge_task, "rebr", 1024, NULL, 3, NULL);
}

bool pt_wifi_bridged(void)
{
    return bridged;
}

void pt_wifi_rails_off(void)
{
    if (!bridged)
        return;
    wifi_link_stop();
    wifi_link_release(WIFI_OWNER_K230);
    bridged = false;
    wl_trace(0x03);
}

static int cmd_wifi(int argc, char **argv)
{
    const char *op = argc > 1 ? argv[1] : "";

    if (!strcmp(op, "store") || !strcmp(op, "forget"))
        ;                                   /* flash only, no radio */
    else if (!strcmp(op, "scan") || !strcmp(op, "join") || !strcmp(op, "status") || !strcmp(op, "leave") ||
        !strcmp(op, "net")) {
        if (!bring_up())
            return -1;
    }
    if (!strcmp(op, "scan"))
        do_scan();
    else if (!strcmp(op, "join") && argc > 2)
    {
        const char *opt = argc > 4 ? argv[4] : "";
        nodhcp = !strcmp(opt, "nodhcp");
        do_join(argv[2], argc > 3 ? argv[3] : NULL, !strcmp(opt, "auto"),
                !strcmp(opt, "remembered") ? JOIN_FAST : !strcmp(opt, "quick") ? JOIN_QUICK : JOIN_FULL);
    }
    else if (!strcmp(op, "status"))
        do_status();
    else if (!strcmp(op, "leave"))
        do_leave();
    else if (!strcmp(op, "store") && argc > 3) {     /* the credentials as BLE provisioning writes them */
        printf("pt_wifi store: easyflash init %d\r\n", (int)ef_once());
        EfErrCode e1 = ef_set_env_blob("wifi_ssid", argv[2], strlen(argv[2]));
        EfErrCode e2 = ef_set_env_blob("wifi_psk", argv[3], strlen(argv[3]));
        printf("pt_wifi store: %s (easyflash %d %d)\r\n", e1 == EF_NO_ERR && e2 == EF_NO_ERR ? "credentials stored" : "failed",
               (int)e1, (int)e2);
        if (e1 == EF_NO_ERR && e2 == EF_NO_ERR)
            ble_credentials_stored();               /* as a BLE store: a running bridge restarts on them (test040) */
        if (e1 == EF_NO_ERR && e2 == EF_NO_ERR)
            ble_credentials_stored();               /* as a BLE store: a running bridge restarts on them (test040) */
    } else if (!strcmp(op, "forget")) {                /* the remembered AP off: the next join scans (quick) */
        ef_once();
        ef_del_env("wifi_ap");
        printf("pt_wifi forget: remembered AP cleared\r\n");
    }
    else if (!strcmp(op, "bridge"))
        do_bridge();
    else if (!strcmp(op, "link"))
        do_link();
    else if (!strcmp(op, "net"))
        do_net(argc > 2 ? argv[2] : NET_HOST);
    else
        printf("usage: pt_wifi scan | join <ssid> [psk] | status | leave | net [host] | bridge | link\r\n");
    return 0;
}
SHELL_CMD_EXPORT_ALIAS(cmd_wifi, pt_wifi, test100 Wi-Fi on the BL616 alone: scan | join ssid psk | status | leave | net host | bridge);
#endif
