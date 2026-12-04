/*
 * The credential check's results and the parts of it that are plain logic (host-tested in
 * test/test_wifi_check.c): how a failed join is read, and the HTTP status line of the internet
 * probe. wifi_check.c does the rest on the SDK.
 *
 * The state is what BLE provisioning reports on its status characteristic (ble_pairing.h), and
 * the Android app reads the same numbers: keep them in step with android/.../MainActivity.kt.
 */
#ifndef LEAKCAM_WIFI_CHECK_CALC_H
#define LEAKCAM_WIFI_CHECK_CALC_H

#include <stddef.h>
#include <stdint.h>

enum wifi_check_state {
    WIFI_CHK_IDLE = 0x00,
    WIFI_CHK_JOINING = 0x01,          /* looking for the network and joining it */
    WIFI_CHK_ADDRESS = 0x02,          /* joined: the password is right; asking DHCP for an address */
    WIFI_CHK_INTERNET = 0x03,         /* have an address: resolving and fetching the probe URL */
    WIFI_CHK_SAVED = 0x04,            /* the credentials are stored (after a passed check, or unchecked) */
    /* failures: nothing is stored */
    WIFI_CHK_NOT_FOUND = 0x10,        /* no such SSID on 2.4 GHz */
    WIFI_CHK_WRONG_PASSWORD = 0x11,   /* detail: 802.11 reason code */
    WIFI_CHK_JOIN_FAILED = 0x12,      /* detail: 802.11 status code, else reason code */
    WIFI_CHK_NO_ADDRESS = 0x13,       /* no DHCP lease */
    WIFI_CHK_NO_DNS = 0x14,           /* the probe host did not resolve */
    WIFI_CHK_NO_INTERNET = 0x15,      /* resolved, but no TCP connection to it */
    WIFI_CHK_CAPTIVE = 0x16,          /* an answer other than 204 (login page, proxy): detail = HTTP status */
    WIFI_CHK_BUSY = 0x17,             /* the check could not start: the station stayed busy */
    WIFI_CHK_SAVE_FAILED = 0x18,      /* flash write failed */
    WIFI_CHK_NO_API = 0x19,           /* the internet answered, the LEAKCAM API did not: detail = its HTTP status, 0 none
                                   * (api.h; the check's end goal, DESIGN.md 5.3.1) */
};

/* a join that ended without a connection: the network was seen, so either the key did not
 * match or the access point refused for another reason. Wrong keys show as the 4-way handshake
 * failing (802.11 reason 15, its group-key step 16, a MIC failure 14, 802.1X failure 23) or as
 * an SAE/auth challenge failure (status 15). The SDK fills neither for a wrong WPA2 key (both 0,
 * tests/test106 2026-10-30); its own firmware status (fw_status, macsw.h WLAN_FW_*) says it:
 * 33 no EAPOL 3/4 (the router checked the key and dropped it), 8 PSK timeout, 27 deauth during
 * the handshake, 29/30 WPA3 SAE confirm/commit failed. */
static inline enum wifi_check_state wifi_chk_join_failure(uint16_t fw_status, uint16_t status_code, uint16_t reason_code,
                                                      uint16_t *detail)
{
    if (fw_status == 8 || fw_status == 27 || fw_status == 29 || fw_status == 30 || fw_status == 33) {
        *detail = fw_status;
        return WIFI_CHK_WRONG_PASSWORD;
    }
    if (status_code == 15 || reason_code == 14 || reason_code == 15 || reason_code == 16 || reason_code == 23) {
        *detail = status_code == 15 ? status_code : reason_code;
        return WIFI_CHK_WRONG_PASSWORD;
    }
    *detail = status_code ? status_code : reason_code;
    return WIFI_CHK_JOIN_FAILED;
}

/* the status code of "HTTP/1.x NNN ...", or -1 */
static inline int wifi_chk_http_status(const char *buf, size_t n)
{
    if (n < 12 || buf[0] != 'H' || buf[1] != 'T' || buf[2] != 'T' || buf[3] != 'P' || buf[4] != '/' ||
        buf[5] != '1' || buf[6] != '.' || buf[8] != ' ')
        return -1;
    int code = 0;
    for (int i = 9; i < 12; i++) {
        if (buf[i] < '0' || buf[i] > '9')
            return -1;
        code = code * 10 + (buf[i] - '0');
    }
    return (n == 12 || buf[12] == ' ' || buf[12] == '\r') ? code : -1;
}

#endif
