/* The Wi-Fi bridge for an upload: see bridge.h. Its log lines keep the "media:" they had in the pictures' file. */
#include "bridge.h"

#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "leakcam.h"
#include "shot.h"

#define WIFI_WAIT_MS  5000              /* WIFI's answer through the link's thread (5 sends of 300 ms) */
#define RESCAN_S      10                /* the BL616's SDIO device is up within ~1 s of the WIFI's ACK (capture.c) */
#define BL616_IOCTL_RESCAN 0x4c01       /* bl616_nethub.h: /dev/bl616 binds the SDIO card */

static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static bool wifi_want, wifi_done, wifi_ok;

/* WIFI through the relay, then the SDIO card bound (wlan0 then comes up and takes its address from DHCP) */
bool bridge_up(void)
{
    pthread_mutex_lock(&mu);
    wifi_want = true;
    wifi_done = false;
    struct timespec end;
    clock_gettime(CLOCK_REALTIME, &end);
    end.tv_sec += WIFI_WAIT_MS / 1000;
    while (!wifi_done && pthread_cond_timedwait(&cv, &mu, &end) == 0)
        ;
    bool ok = wifi_done && wifi_ok;
    wifi_want = false;
    pthread_mutex_unlock(&mu);
    if (!ok) {
        logmsg("media: WIFI not taken by the BL616");
        return false;
    }
    /* by time, not tries: right after the K230's boot /dev/bl616 may not exist yet (ENOENT 1 s after the start: every
     * try failed at once, test143 --cold 2026-11-12); a rescan itself waits up to 3 s for the card */
    struct timespec t0;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    while (shot_since_ms(&t0) < RESCAN_S * 1000) {
        int fd = open("/dev/bl616", O_RDWR);
        bool up = fd >= 0 && ioctl(fd, BL616_IOCTL_RESCAN, NULL) == 0;
        if (fd >= 0)
            close(fd);
        if (up)
            return true;
        usleep(250000);
    }
    logmsg("media: the BL616's SDIO card did not come up: %s", strerror(errno));
    return false;
}

bool bridge_wanted(void)
{
    pthread_mutex_lock(&mu);
    bool w = wifi_want && !wifi_done;
    pthread_mutex_unlock(&mu);
    return w;
}

void bridge_answer(bool acked)
{
    pthread_mutex_lock(&mu);
    wifi_ok = acked;
    wifi_done = true;
    pthread_cond_broadcast(&cv);
    pthread_mutex_unlock(&mu);
}

