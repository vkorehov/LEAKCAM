/* test162: the autofocus pick (firmware/k230_app/main/af.c) on made-up sweeps, built and run on the host by run.py:
 *     cc -I firmware/k230_app/main -I firmware/k230_app/common -o af_cases tests/test162-autofocus/af_cases.c firmware/k230_app/main/af.c -lm
 * One line per case, "ok" or "FAIL"; exit 1 when any failed. */
#include <math.h>
#include <stdio.h>

#include "af.h"

static int failed;

/* a tile whose sharpness peaks at lens code `peak`: `top` there, falling to `top` x `floor` far away, `width` codes
 * to half the way down */
static float bell(unsigned code, unsigned peak, float top, float floor, float width)
{
    float d = ((float)code - (float)peak) / width;
    return top * (floor + (1 - floor) * expf(-d * d * 0.693f));
}

static void expect(const char *name, unsigned slot, int want_rc, unsigned want_code, unsigned want_sharp,
                   unsigned want_detail)
{
    unsigned code = 9999, sharp = 9999, detail = 9999;
    int rc = af_pick(slot, &code, &sharp, &detail);
    int ok = rc == want_rc && (rc != 0 || (code == want_code && sharp == want_sharp && detail == want_detail));
    printf("%s %s: rc %d", ok ? "ok" : "FAIL", name, rc);
    if (rc == 0)
        printf(", code %u, %u of %u tiles (want code %u, %u of %u)", code, sharp, detail, want_code, want_sharp,
               want_detail);
    printf("\n");
    failed += !ok;
}

int main(void)
{
    /* 1: one plane, every tile sharpest at 448 */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 20; t++)
            af_add(0, c, t, bell(c, 448, 40, 0.1f, 100));
    expect("one plane: its code, every tile", 0, 0, 448, 20, 20);

    /* 2: two planes too far apart for one position: the bigger one wins */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 20; t++)
            af_add(0, c, t, bell(c, t < 14 ? 256 : 768, 40, 0.1f, 80));
    expect("two planes far apart: the bigger one", 0, 0, 256, 14, 20);

    /* 3: two planes near each other with wide peaks: the position between them keeps both sharp */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 20; t++)
            af_add(0, c, t, bell(c, t < 10 ? 384 : 512, 40, 0.1f, 300));
    expect("two planes near: the code between them, every tile", 0, 0, 448, 20, 20);

    /* 4: a plain wall: scores barely move with the lens */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 20; t++)
            af_add(0, c, t, 5.0f + 0.001f * (float)c);
    expect("a plain wall: no pick", 0, -1, 0, 0, 0);

    /* 5: a dark view: a peak, but under one point (grain) */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 20; t++)
            af_add(0, c, t, bell(c, 448, 0.8f, 0.1f, 100));
    expect("grain only (best score under 1): no pick", 0, -1, 0, 0, 0);

    /* 6: a camera without a motor: the same picture at every code */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 20; t++)
            af_add(0, c, t, 30.0f + (float)t);
    expect("no motor (the same scores at every code): no pick", 0, -1, 0, 0, 0);

    /* 7: a tie in tiles: the position with the higher sum of score / best */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64) {
        af_add(0, c, 0, c == 128 ? 40 : c == 640 ? 37 : 4);     /* sharp at 128, 92 % at 640 */
        af_add(0, c, 1, c == 640 ? 40 : c == 128 ? 37 : 4);     /* sharp at 640, 92 % at 128 */
        af_add(0, c, 2, c == 640 ? 40 : c == 128 ? 20 : 4);     /* sharp only at 640 */
        af_add(0, c, 3, c == 128 ? 40 : c == 640 ? 10 : 4);     /* sharp only at 128, and much worse at 640 */
    }
    expect("a tie in tiles: the higher sum of shares", 0, 0, 128, 3, 4);

    /* 8: tiles outside the lens circle are never given; the cameras are apart; a new sweep forgets the last */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 70; t += 2) {
            af_add(0, c, t, bell(c, 64, 40, 0.1f, 100));
            af_add(1, c, t, bell(c, 896, 40, 0.1f, 100));
        }
    expect("every second tile given, camera 0", 0, 0, 64, 35, 35);
    expect("every second tile given, camera 1", 1, 0, 896, 35, 35);
    af_reset();
    expect("after a reset: nothing", 0, -1, 0, 0, 0);

    /* 9: the fine pass: positions added after the coarse sweep count the same */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 20; t++)
            af_add(0, c, t, bell(c, 480, 40, 0.1f, 40));
    for (int q = -3; q <= 3; q++)
        for (unsigned t = 0; q && t < 20; t++)
            af_add(0, (unsigned)(448 + q * 16), t, bell((unsigned)(448 + q * 16), 480, 40, 0.1f, 40));
    expect("the fine pass finds the peak between two coarse steps", 0, 0, 480, 20, 20);

    /* 11: a lens that does not leave its rest below code 320 (the same picture from 0 to 320, grain apart): the
     * lowest of those codes, whatever the grain favours */
    af_reset();
    for (unsigned c = 0; c <= 1023; c += 64)
        for (unsigned t = 0; t < 10; t++)
            af_add(0, c, t, c <= 320 ? 5.0f + 0.05f * (float)((c / 64 * 7 + t * 3) % 5) : 0.5f);
    expect("the same sharpness from 0 to 320: the lowest code", 0, 0, 0, 10, 10);

    /* 10: what the table cannot hold is left out, nothing written past it */
    af_reset();
    af_add(2, 0, 0, 50);
    af_add(0, 0, 96, 50);
    for (unsigned c = 0; c < 200; c++)
        for (unsigned t = 0; t < 4; t++)
            af_add(1, c * 5, t, bell(c * 5, 100, 40, 0.1f, 8));
    expect("a camera slot that does not exist: no pick", 2, -1, 0, 0, 0);
    expect("a tile past the table: left out", 0, -1, 0, 0, 0);
    expect("more positions than the table: the first 136 kept, the peak among them", 1, 0, 100, 4, 4);
    return failed ? 1 : 0;
}
