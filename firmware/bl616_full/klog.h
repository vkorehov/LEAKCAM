/*
 * Console text for the server (DESIGN.md 5.3.11 "The K230's console over the check-in link"; user 2026-12-20:
 * "forward console over long polling link"): with no cable on the bench the K230's lines (its program's, the
 * kernel's) were out of reach, and a fault showed only as the one FATAL line of the crash record. The text that goes
 * to the second USB port is also kept here, the last KLOG_CAP bytes, and sent in pieces after a check-in's answer on
 * the same joined link (wifi_check.h `extra`): POST /v1/devices/<id>/klog?o=<the piece's offset in the whole text>,
 * plain text. A piece counts as sent only on the server's 200; text older than the ring is lost and the offset shows
 * the gap. RAM only: a BL616 reset starts at 0 again (the server sees the offset fall).
 *
 * The BL616's own console text goes the same way as a second log (.../blog?o=), but only while the server's console
 * order has its window open (rcon.h, 2026-12-21: the tests without a cable): never else, so a board in use sends
 * nothing of it and a check-in's own lines cannot start the next check-in.
 */
#ifndef LEAKCAM_KLOG_H
#define LEAKCAM_KLOG_H

#include <stdbool.h>

#include "wifi_check.h"

void klog_put(const char *p, unsigned n);   /* the K230's console text (k230_session.c's sink) */
/* the BL616's own console text (usb_console_tee's sink; any context): kept while the window is open */
void klog_own(const char *p, unsigned n);
/* the window for the BL616's own text; closing it sends what was kept with a check-in at once */
void klog_own_window(bool open);
/* a check-in runs: its own lines ride with the next one and ask for none of their own */
void klog_checkin(bool running);
bool klog_pending(void);                    /* text the server does not hold yet that is worth a check-in */
bool klog_quiet(void);                      /* no new text for a while (or a window just closed): send it now */
/* wifi_check_target.extra: the next piece as a request, the last one's result taken first */
bool klog_extra(struct wifi_check_target *x, int last);

#endif
