# test162: autofocus on the motorised-focus cameras (whole product flow, product firmware)

Status: **not passed** (2026-12-20): 19 of 20 checks on a still bench with the film off the lenses; cam1's one position (512, on the wires) is less sharp over the whole picture than the fixed position 341. Its view has detail at two distances: no single position serves it, test163 (2-3 positions merged) covers it

DESIGN.md 5.3.31. User 2026-12-20: "i connected two cameras with motorized focus", "test them and lest code taking
picture with ideal focus", "we need to take best picture possbiel under various condition, and maximize focus at all
areas visible", "cover with testcases motorized focus". The lens position of each camera is picked from one sweep of
the lens: the position at which the most tiles with detail are within 90 % of their own best sharpness (af.c).

## Setup

Product BL616 pair + product K230 image, full firmware, USB power, the server on the PC (its answers mocked). Two
OV5647 modules with a focus motor (I2C 0x0C on each camera's bus: slot 0 /dev/i2c0, slot 1 /dev/i2c4). The bench as
it is; the board does not move during the run. A view with detail at some distance in front of each camera gives the
comparisons something to judge; a camera that sees too little is reported and left out of them.

## Needs (build features and dependencies)

K230: af.c / af.h (the pick), vcm.c / vcm.h (the motors), focus.c (tile scores), job.c (`sim_curve`: `afstep=`,
`af=`; `af_frame`, `af_step`, the shot line's `af=`). Runner: focus_sweep.py (`parse`, `picks`, `pick`), pictures.py
(`measure` edge, `shoot`, `sim_tokens`), phone.py `check_answer`. Host: a C compiler for af_cases.c.

## Steps

`tests/test162-autofocus/run.py`:
1. af_cases.c built with the board's af.c and run on the host: 15 made-up sweeps (one plane, two planes far apart and
   near, a plain wall, grain only, no motor, a tie, tiles outside the lens circle, two cameras, a reset, the fine
   pass, the table's bounds).
2. Two leak checks with `afstep=64` (the range in 16 steps, then the 6 quarter steps round each camera's best), the
   console kept; four more with the lenses held (`af=` 0, 341, 682, 1023). The sim file removed before and after.
3. Checks: both motors take a position (`af=` in each shot line); every position scored; each camera logs its pick and its shot line carries it; the
   board's pick equals the pick from its logged scores (the same rule on the host); the second sweep gives the same
   sharpness (edge within 10 %, the pick within 128); the autofocus picture's edge at least 90 % of the sharpest fixed position's; `af=` holds
   both lenses.

## Pass

Every check of step 3, for each camera with at least 8 tiles with detail, and at least one such camera.

## Result

2026-12-20, the bench as it lay (both cameras up at a dim ceiling with a lamp, things close beside them), the
protective film off the lenses:
- The pick's rules: 15 of 15 host cases.
- Both motors answer at 0x0C; 22 positions scored per camera; picks logged and in the shot lines.
- cam1 picks 512, cam0 picks 0 (its scores are flat from code 0 to 320 and fall from 384; of positions as sharp
  the lowest code is taken). A second sweep gives the same: cam0 0 then 0, edge 7.09 then 7.01; cam1 512 then 512,
  edge 9.43 then 9.45.
- cam0 (the ceiling alone): the autofocus picture is the sharpest, edge 7.09 against 6.93 / 5.37 / 1.40 / 1.45 at
  the fixed positions 0 / 341 / 682 / 1023.
- Failed, cam1 (wires and the board's edge near the lens, the ceiling behind): the autofocus picture's edge 9.43
  against 9.70 / 11.66 / 8.74 / 6.54 at 0 / 341 / 682 / 1023. The pick takes the position where the most tiles with
  detail are near their best (the wires, at 512); over the whole picture a position between the wires and the
  ceiling (341) scores higher, with neither sharp. One position cannot be the best picture of this view.
- `af=` held both lenses at each of the four positions.
- A leak check with the sweep: 8.2 s.

Open:
- cam1's check in a view with two distances: the answer is test163's 2-3 positions merged (decided, DESIGN.md
  5.3.31), not another single-position rule. This test's comparison then belongs to views with one distance (cam0's
  here); to decide with the user whether the check is limited to those.
- The lens motors' hysteresis is not measured (positions are reached from below as a precaution).
- One scene only. To run in: a near floor view, a far ceiling view, a crowded view, the dark room with the LEDs.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: the K230 stays on (USB) | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 156 s automated (run.py, 2026-12-20), no setup | - | |
| Autofocus | cam0 code 48, 2 of 3 tiles with detail sharp; cam1 code 448, 10 of 19 tiles with detail sharp; cam1 edge 8.30 vs fixed best 7.67 | every tile with detail sharp | pick and tiles per camera; edge against the fixed positions |
| Speed / rate against the top | a leak check with the sweep 8.2 s (19-22 lens positions) | a leak check without the sweep (test153) | the sweep's cost |
| Current idle / during (min / avg / peak) | n/a: on USB power; the coil current is an open item (DESIGN.md 5.3.31) | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: on USB | - | |
| Per day | n/a: on USB | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: test153 repeats the same check | no leak | |
| Image (sizes) | the K230 image of 2026-12-20 with af.c, vcm.c | minimal image (rule) | |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | af.c + vcm.c + the sweep in job.c: +4.1 KB of program file (1062872 -> 1066984 B), +104 KB of .bss (af.c's score table, 2 x 136 x 96 floats) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the K230 stays on (USB power).

## Battery energy

n/a: on USB.
