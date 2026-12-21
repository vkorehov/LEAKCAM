/*
 * The program's side of the BL616, the same in both images' programs (main/leakcam.c, video/leakcam_video.c):
 *
 *  - K230_ALIVE (GPIO2 -> BL616 IO01) toggles every 500 ms while the program runs: the BL616 keeps the K230 powered
 *    while the edges come and cuts the power 2 s after the last one; there is no shutdown command;
 *  - the link: /dev/link (UART1, LINK_BAUD; the kernel's link_mux passes only valid frames here, the console text that
 *    shares the wire goes to the console), protocol in k230_link.h: every command answered ACK/NAK, resent after
 *    LINK_ACK_TIMEOUT_MS, LINK_TRIES sends. One thread uses it (the program's command loop);
 *  - the battery: VBAT through R59/R61 (VBAT/3) on ADC_1, readable only while the K230 runs (tests/test023), read at the
 *    start and sent with every frame as the attribute ;b=<mV> (k230_link.h): the BL616 keeps it for the phone and the
 *    server (DESIGN.md 5.3.9). On USB power it reads the charger's output rail, not the cell: the BL616 knows the power
 *    (PGOOD) and does not keep that one;
 *  - the clock: the BL616's ;t=<unix s> on its frames sets CLOCK_REALTIME when it is more than 5 s off (5.3.12);
 *  - the log lines and the program's failure (leakcam.h).
 */
#ifndef LEAKCAM_LINK_H
#define LEAKCAM_LINK_H

#include <stdbool.h>
#include <stdint.h>

#include "k230_link.h"

struct link_frame {
    char cmd[16];
    char arg[LINK_MAX_LINE];
    unsigned seq;
};

/* the link and the heartbeat up, the start's lines logged (version: the build's name, also in every STATUS), READY
 * said and the BL616's WAKE taken into *wake. No link, no WAKE: the program ends (fatal) */
void link_up(const char *version, struct link_frame *wake);
/* a command sent and its answer waited for, resending; the BL616's commands arriving meanwhile wait for link_next() */
enum link_end link_cmd(const char *cmd, const char *arg);
/* the BL616's next command, within timeout_ms (0: what has arrived) */
bool link_next(struct link_frame *f, int timeout_ms);
/* every minute, or now: the battery read again and STATUS sent (uptime, version, die temperature, memory) */
void link_status(bool now);
/* for poll(): readable when a frame may wait */
int link_poll_fd(void);
uint64_t link_now_ms(void);
/* the heartbeat stopped: the BL616 cuts the power 2 s later */
void link_down(void);

#endif
