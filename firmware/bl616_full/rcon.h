/*
 * The console without a cable (user 2026-12-21: the high level tests "to be able to run over wifi"; DESIGN.md 5.3.11
 * "The console over the check-in link"): the server's check-in answer carries a console order,
 *   "console":{"cmd":"<a line for this shell>","k230":"<a line for the K230's console>","n":<its number>,"ms":<ms>}
 * (cmd, k230: one, the other or neither). The line is run as if typed on the cable; for `ms` everything this
 * console prints is kept for the server (klog.h, the second log), between the lines "console <n>: ..." and
 * "console <n>: end"; the K230's text goes there always. The server gives an order to one answer only: an order that
 * resets the board (reboot, isp) must not come again after the reset; a lost one shows as no "console <n>" line and
 * is asked again by the bench.
 */
#ifndef LEAKCAM_RCON_H
#define LEAKCAM_RCON_H

/* the console's text also to the server's log; once, at the start */
void rcon_init(void);
/* a check-in's answer: its console order, if any, taken; called while the check-in's link is still up, and back only
 * after the window when it is short (rcon.c WAIT_MAX_MS) */
void rcon_answer(const char *body);

#endif
