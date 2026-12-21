/*
 * Focus merge (DESIGN.md 5.3.31, tests/test163; user 2026-12-20: "our priority is surfaces", "we need range of
 * focuses. 2..3", the merge on the board): one picture sharp near and far from the shots of one view at 2 or 3 lens
 * positions. The first shot (the lens at rest: the room) is the held frame; every further shot is laid onto it in
 * place, block by block where it is the sharper one. No sum or copy buffers (a 5 MP frame is 7.6 MB, as stack.h).
 *
 * A shot at another lens position shows the view larger (+7 % at code 512) and a little shifted: it is first fitted
 * to the held frame (a scale about the centre and a shift, found on small copies), then read through that fit.
 */
#ifndef LEAKCAM_AFMERGE_H
#define LEAKCAM_AFMERGE_H

#include <stdint.h>

#define AFM_BLOCK 64            /* luma pixels a block's side */
#define AFM_BLOCKS 1400         /* 2592 x 1944 has 41 x 31 = 1271 */

struct afm {
    unsigned w, h, stride, bw, bh;
    float e[AFM_BLOCKS];        /* the gradient energy of what each block of the held frame holds now */
    uint8_t from[AFM_BLOCKS];   /* the shot it came from (0: the first) */
};

/* a new merge: the held frame's own blocks measured. 0, -1: a frame with more blocks than AFM_BLOCKS */
int afm_start(struct afm *m, const uint8_t *y, unsigned w, unsigned h, unsigned stride);

/* shot number `shot` (1, 2) laid onto the held frame (acc_y, acc_uv: NV12, written in place) where it is sharper:
 * a block is taken when the shot's energy there is over AFM_GAIN x the block's present one and AFM_STEP more (the earlier shot stays
 * on a draw: the room first) and the shot covers it. `scale_hint`: the expected size of the shot's picture against
 * the held one (1.0 when unknown). *scale, *dx, *dy: the fit found (the held frame's pixel (x, y) is the shot's
 * (cx + scale (x - cx) + dx, cy + scale (y - cy) + dy)); *taken: blocks taken.
 * 0; -1: no memory for the small copies, nothing written; -2: no fit (the pictures do not match), nothing written */
int afm_add(struct afm *m, uint8_t *acc_y, uint8_t *acc_uv, const uint8_t *y, const uint8_t *uv, unsigned shot,
            float scale_hint, float *scale, float *dx, float *dy, unsigned *taken);

#endif
