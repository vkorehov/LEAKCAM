/*
 * The Wi-Fi bridge for an upload (the BL616's radio as the K230's wlan0, DESIGN.md 5.3.13): a thread that wants the
 * network calls bridge_up(); the thread that owns the link (the program's command loop) sends the WIFI command for it.
 */
#ifndef LEAKCAM_BRIDGE_H
#define LEAKCAM_BRIDGE_H

#include <stdbool.h>

/* WIFI through the link's thread, then the SDIO card bound (wlan0 then comes up and takes its address from DHCP):
 * the network for an upload; false: none */
bool bridge_up(void);
/* the link's thread: true while a thread waits in bridge_up() (send WIFI, then bridge_answer) */
bool bridge_wanted(void);
void bridge_answer(bool acked);

#endif
