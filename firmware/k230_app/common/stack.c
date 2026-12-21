/* stack.h; the host test: tests/test159-frame-stacking/host/stack_host.c */
#include "stack.h"

void stack_add(uint8_t *acc, const uint8_t *x, size_t len, unsigned k)
{
    if (k < 2 || k > STACK_MAX)
        return;
    /* (s + k/2) / k by a multiply: m = 2^20 / k + 1 is exact for every sum up to 8 x 255 + 4 (the host test checks
     * all of them); a division per byte costs ~10x on the C908 */
    /* an exact half rounded up or down by (i ^ i >> 1) & 1: up always biased the result +0.25 of a level after 8
     * frames (the host test, 2026-11-19); by the byte's parity alone NV12's U (even bytes) would go up, V down */
    uint32_t km = k - 1, m = (1u << 20) / k + 1, half[2] = { k / 2, (k - 1) / 2 };
    for (size_t i = 0; i < len; i++)
        acc[i] = (uint8_t)(((acc[i] * km + x[i] + half[(i ^ i >> 1) & 1]) * m) >> 20);
}
