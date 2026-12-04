/* Frame stacking (DESIGN.md 5.3.21 "The KPU is the photographer", "Several short frames"): the shot's frame as the mean
 * of several frames of the same exposure, kept in place in the held frame (no sum buffers: a 5 MP frame's would be
 * ~15 MB a camera, the program's heap has ~7 MB free) */
#ifndef STACK_H
#define STACK_H

#include <stddef.h>
#include <stdint.h>

#define STACK_MAX 8     /* frames at most: the sum (8 x 255 + 4) stays exact in the reciprocal below */

/* acc holds the mean of k - 1 frames; x is the k-th (2 <= k <= STACK_MAX): acc becomes the mean of k, rounded to the
 * nearest (an exact half up or down, alternating in luma, U and V alike: no bias; at most half a level a step, ~2.2 after 8 frames at
 * worst, far under the sensor's grain) */
void stack_add(uint8_t *acc, const uint8_t *x, size_t len, unsigned k);

#endif
