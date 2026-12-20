/*
 * Contrast autofocus (DESIGN.md 5.3.31, tests/test162): the lens position of a motorised-focus camera (vcm.h) that
 * leaves the most of its picture sharp, picked from the tile scores (focus.h) of one sweep of the lens.
 */
#ifndef LEAKCAM_AF_H
#define LEAKCAM_AF_H

/* a new sweep: every camera's scores forgotten */
void af_reset(void);
/* a tile's sharpness (focus.h's tile score x 100) with camera `slot`'s lens at `code`. Tiles outside the lens circle
 * are never given. More positions or tiles than the table holds (AF_CODES, AF_TILES in af.c) are left out */
void af_add(unsigned slot, unsigned code, unsigned tile, float score);
/* the position for the shot: the one at which the most tiles with detail have at least 90 % of their own best score
 * (the same sharpness to the eye), the higher sum of score / best deciding a tie; of positions as good as that
 * (the same tiles, the sum within 2 %) the lowest code. *sharp = those tiles, *detail = the
 * tiles with detail (their best >= 1.5 x their lowest and >= 1: a plain wall has nothing to focus on).
 * 0, -1: no tile with detail (a dark or plain view) */
int af_pick(unsigned slot, unsigned *code, unsigned *sharp, unsigned *detail);
/* the positions for a merged picture (afmerge.h; DESIGN.md 5.3.31 "surfaces first"): out[0] the lowest code of the
 * sweep (the lens at rest: the room's surfaces, far and often too plain for any tile to score), then up to most - 1
 * codes, each the one that serves (AF_KEEP of their best) the most tiles with detail no earlier one serves, at least
 * a tenth of all of them and at least 2 (one tile alone gave the merged picture no block, cam0 2026-12-20), the
 * lower code on a draw. No position among the codes at which the lens has not left its
 * rest (the median of the tiles sharp at rest still within 10 % of its rest score, every lower code too): the
 * picture there is the rest picture. The host's twin: tools/test-runner/focus_sweep.py stack(). Returns how many
 * (1 .. most; 0: no sweep for this camera) */
unsigned af_stack(unsigned slot, unsigned *out, unsigned most);

#endif
