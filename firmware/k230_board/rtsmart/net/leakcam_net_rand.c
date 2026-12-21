/*
 * The kernel network stack's random numbers: lwIP's LWIP_RAND (the first local port of a boot, DHCP and DNS ids) and
 * LWIP_HOOK_TCP_ISN (a connection's first sequence number); install.sh points lwipopts.h here and puts this file
 * into app_canmv.
 *
 * Why (2026-12-21, tests/test147): the SDK's LWIP_RAND was the C library's rand(), never seeded, and lwIP's own
 * sequence numbers start at 6510 at every boot. So after every K230 start the first connection left from port 64023,
 * the second from 64024 and so on, each with nearly the same sequence number. The server keeps a cleanly closed
 * connection for 120 s (TIME_WAIT, Windows; measured), and a new connection from the same address and port with a
 * sequence number not above the old one's is not let in until then. A leak check (4 connections) followed within
 * 2 minutes by a video (the K230 restarted in its video image) gave "no connection" on both uploads after 37 s each;
 * the same after an image download.
 *
 * The numbers come from the 27 MHz timer's count at the moment of each call, mixed (splitmix64): the count at the
 * stack's start differs from boot to boot (DDR training and NAND reads do not take the same time twice), a
 * connection's moment more so (the radio). Not a cryptographic source: nothing secret is drawn from it.
 */
#include <rthw.h>
#include <rtthread.h>
#include <stdint.h>

unsigned int leakcam_net_rand(void)
{
    static uint64_t state;
    uint64_t now;
    __asm__ volatile("rdtime %0" : "=r"(now));
    rt_base_t level = rt_hw_interrupt_disable();
    state += now + 0x9E3779B97F4A7C15ull;
    uint64_t z = state;
    rt_hw_interrupt_enable(level);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return (unsigned int)((z ^ (z >> 31)) >> 16);
}
