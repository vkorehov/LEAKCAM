/*
 * The room's light flicker, measured by the sensor itself (DESIGN.md 5.3.21 "Flicker"; user 2026-11-18: "flickering
 * is another aspect how can we separate lights", "it should be split by blocks of image"). The OV5647 reads its rows
 * one after another, so a light whose intensity flickers shows as horizontal bands in a short exposure. Two frames in
 * a row with the LEDs off: the ratio of their row brightness cancels the scene (it is the same in both) and keeps the
 * bands (they move between frames: 100 Hz by 2/3 of a cycle at 15 fps). The strongest band frequency over the whole
 * frame, then each block's strength at it: a lamp lights part of a room.
 * Not seen: a flicker whose cycles fit the frame period exactly (120 Hz at 15 fps = 8 cycles: the bands stand still
 * and cancel too; 60 Hz mains, open), a light that is steady (daylight, our LEDs, LED lamps on steady current).
 */
#ifndef LEAKCAM_FLICKER_H
#define LEAKCAM_FLICKER_H

#include <stdint.h>

#define FLK_GW   4          /* the blocks: 4 across, 3 down (DESIGN.md 5.3.21's map) */
#define FLK_GH   3
#define FLK_DARK 8          /* the frames' mean below it: too dark to tell (the dark room: nothing to measure) */
#define FLK_MIN  0.5f       /* % of the brightness: a weaker band is noise */

struct flicker {
    unsigned mean;                  /* the frames' brightness, 0-255 */
    float hz;                       /* the strongest band frequency over the whole frame; 0: no flicker */
    float strength;                 /* its amplitude, % of the brightness (of the two frames' ratio) */
    float block[FLK_GH][FLK_GW];    /* each block's amplitude at hz, %; 0s when hz is 0 */
};

/* two frames' lumas (the same size and stride, consecutive), row_us: the time between two rows of these frames (the
 * sensor's 32.5 us x the rows per row of a scaled channel) -> f; 0 measured, -1 too dark */
int flicker_measure(const uint8_t *y1, const uint8_t *y2, unsigned w, unsigned h, unsigned stride, float row_us,
                    struct flicker *f);

#endif
