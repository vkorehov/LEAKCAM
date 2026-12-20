/*
 * The K230's console text for the server (DESIGN.md 5.3.11 "The K230's console over the check-in link"; user
 * 2026-12-20: "forward console over long polling link"): with no cable on the bench the K230's lines (its program's,
 * the kernel's) were out of reach, and a fault showed only as the one FATAL line of the crash record. The text that
 * goes to the second USB port is also kept here, the last KLOG_CAP bytes, and sent in pieces after a check-in's
 * answer on the same joined link (wifi_check.h `extra`): POST /v1/devices/<id>/klog?o=<the piece's offset in the
 * whole text>, plain text. A piece counts as sent only on the server's 200; text older than the ring is lost and the
 * offset shows the gap. RAM only: a BL616 reset starts at 0 again (the server sees the offset fall).
 */
#ifndef LEAKCAM_KLOG_H
#define LEAKCAM_KLOG_H

#include <stdbool.h>

#include "wifi_check.h"

void klog_put(const char *p, unsigned n);   /* the K230's console text (k230_session.c's sink) */
bool klog_pending(void);                    /* text the server does not hold yet */
bool klog_quiet(void);                      /* no new text for KLOG_QUIET_MS: worth a check-in of its own */
/* wifi_check_target.extra: the next piece as a request, the last one's result taken first */
bool klog_extra(struct wifi_check_target *x, int last);

#endif
