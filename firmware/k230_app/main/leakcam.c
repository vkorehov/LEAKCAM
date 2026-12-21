/*
 * leakcam: the K230 product program of the normal image (RT-Smart user space), started at boot through
 * RTT_AUTO_EXEC_CMD. The video image has its own, video/leakcam_video.c (DESIGN.md 5.3.14).
 *
 * One program, the same on every power-up (user, 2026-11-06, DESIGN.md 5.3.8): the K230 knows nothing of the BL616's
 * firmwares or why it was powered. It says READY, takes the WAKE's data (clock, sensors, the last battery), then runs
 * the USB relay as a service that always runs, and the leak check in parallel (job.c: one per CHECK, the pictures
 * uploaded and the server's answer waited for, sent as DONE with the next wake and check-in interval, DESIGN.md
 * 5.3.30). The BL616 owns the power: on USB power it keeps the K230 on, on battery it cuts it once DONE came (not
 * while a follow-up within a minute is due); it also gives the cable's lines their meaning (provisioning in the setup firmware,
 * ID/PIN/SETUP in the full firmware).
 *
 *  - the heartbeat, the link, the battery and the clock: common/link.h (the video image's program shares them);
 *  - the pictures for the server (media.c, its own thread): the BL616's SHOOT, the relay sends its WIFI and SENT;
 *  - the USB relay (its own thread; the only user of the link after the WAKE: it sends the job's DONE and hands it
 *    the BL616's CHECK):
 *    USB-C 1 is the K230's USB0, the CDC ACM device /dev/ttyGS0 (CherryUSB). Every line the phone
 *    sends goes to the BL616 as the command USB,<line>; every USB,<line> from the BL616 goes back to the phone as a line.
 *    The provisioning itself is the BL616's (the K230 only carries bytes): the lines carry the Wi-Fi credentials, so
 *    nothing here prints them.
 *
 * Instrumented (tests read it from the console, skill leakcam-test-metrics): every step logs "t <ms>" since the K230
 * started (CLOCK_MONOTONIC counts from boot) and the program's heap growth since its start ("heap +<B>": the program
 * break; musl has no mallinfo): at the start, at the WAKE, at the relay start and every 16 relayed lines (a leak shows as
 * growth with the line count; the kernel's own heap is the console's `free`, read by the test before and after).
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "bridge.h"
#include "job.h"
#include "leakcam.h"
#include "leakcam_version.h"   /* written by install.sh: firmware/VERSION + the commit */
#include "link.h"
#include "media.h"

#define USB_DEV                  "/dev/ttyGS0"
#define USB_LINE                 (LINK_MAX_LINE - 24)   /* the line inside $<seq>,USB,<line>;b=<mV>*XX */

static int usb = -1;
static pthread_mutex_t usb_mu = PTHREAD_MUTEX_INITIALIZER;

/* the cable is non-blocking: a full CDC buffer waits for room, up to 500 ms in all; no phone listening drops the rest */
/* n bytes to the cable by the deadline (usb_mu held); false: the phone does not read (or no cable) */
static bool usb_write(const uint8_t *b, size_t n, uint64_t end)
{
    size_t done = 0;
    while (done < n) {
        ssize_t k = write(usb, b + done, n - done);
        if (k > 0) {
            done += (size_t)k;
            continue;
        }
        if ((k < 0 && errno != EAGAIN && errno != EWOULDBLOCK) || link_now_ms() >= end)
            break;
        struct pollfd p = { .fd = usb, .events = POLLOUT };
        (void)poll(&p, 1, 20);
    }
    return done == n;
}

/* one line to the phone on the cable (the newline added); false: not all of it went */
static bool usb_line(const char *s)
{
    char b[LINK_MAX_LINE + 2];
    int n = snprintf(b, sizeof(b), "%s\n", s);
    if (n <= 0 || n >= (int)sizeof(b) || usb < 0)
        return false;
    pthread_mutex_lock(&usb_mu);
    bool ok = usb_write((const uint8_t *)b, (size_t)n, link_now_ms() + 500);
    pthread_mutex_unlock(&usb_mu);
    return ok;
}

/* the cable relay: every line both ways, whatever they mean (DESIGN.md 5.3.8) */
static void usb_relay(void)
{
    usb = open(USB_DEV, O_RDWR | O_NONBLOCK);
    if (usb < 0) {
        fatal("open %s: %s", USB_DEV, strerror(errno));
    }
    char what[48];
    step("relay: USB relay on " USB_DEV);
    unsigned lines = 0;
    char line[USB_LINE];
    size_t len = 0;
    bool too_long = false;
    for (;;) {
        link_status(false);
        struct link_frame f;
        while (link_next(&f, 0)) {               /* the BL616's answers to the phone */
            if (!strcmp(f.cmd, "STATUS"))       /* asked now (the unplug): the battery read and sent at once */
                link_status(true);
            else if (!strcmp(f.cmd, "CHECK"))   /* a leak check now (the RTC, a wet probe): where to upload with it */
                job_request(f.arg);
            else if (!strcmp(f.cmd, "SHOOT"))   /* pictures for the server (media.c) */
                media_request(f.arg);
            else if (!strcmp(f.cmd, "USB") && !usb_line(f.arg))
                logmsg("relay: USB write short");   /* no phone listening: the line is dropped */
        }
        char done[48];
        if (job_result(done, sizeof(done)) && link_cmd("DONE", done) != LINK_ACKED)
            logmsg("DONE not answered");
        if (bridge_wanted())                /* the pictures' upload: the BL616's Wi-Fi bridge for this session */
            bridge_answer(link_cmd("WIFI", NULL) == LINK_ACKED);
        if (media_result(done, sizeof(done)) && link_cmd("SENT", done) != LINK_ACKED)
            logmsg("SENT not answered");
        /* a new image in the other slot: the BL616 cuts the power and, on USB, starts the K230 again on it. Not
         * acknowledged (a BL616 older than the frame): the next power-up boots it all the same */
        if (job_restart() && link_cmd("RESTART", "image") != LINK_ACKED)
            logmsg("RESTART not answered");
        struct pollfd p[2] = { { .fd = usb, .events = POLLIN }, { .fd = link_poll_fd(), .events = POLLIN } };
        if (poll(p, 2, 100) <= 0 || !(p[0].revents & POLLIN))
            continue;
        char buf[64];
        ssize_t n = read(usb, buf, sizeof(buf));
        for (ssize_t i = 0; i < n; i++) {
            char c = buf[i];
            if (c == '\r')
                continue;
            if (c != '\n') {
                if (len < sizeof(line) - 1)
                    line[len++] = c;
                else
                    too_long = true;
                continue;
            }
            line[len] = 0;
            if (too_long)
                usb_line("ERR LONG");
            else if (len && link_cmd("USB", line) != LINK_ACKED)
                fatal("relay: the BL616 did not take a line (link down)");
            if (len && ++lines % 16 == 0) {
                snprintf(what, sizeof(what), "relay: %u lines", lines);
                step(what);
            }
            len = 0;
            too_long = false;
        }
    }
}

static void *relay_service(void *arg)
{
    (void)arg;
    usb_relay();
    return NULL;
}

int main(void)
{
    struct link_frame wake;
    link_up(LEAKCAM_VERSION, &wake);
    pthread_t relay;
    if (pthread_create(&relay, NULL, relay_service, NULL) != 0)
        fatal("relay: no thread");
    job_start();                                /* the leak detection, in parallel with the relay */
    media_start();                              /* the pictures for the server, when the BL616 sends SHOOT */
    pthread_join(relay, NULL);                  /* on until the BL616 cuts the power */
    link_down();
    return 0;
}
