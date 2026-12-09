# test154: the dark room, our LEDs the only light: colour, brightness, noise of the pictures (whole product flow, product firmware)

Status: **reference checks added, not run yet** (2026-11-19). Last run 2026-11-19 05:36-05:37 UTC: the old 6 checks
PASS (grey 0.98-0.99, noise 0.02 / 0.03) but the user found the pictures blurred next to 2026-11-18 21:20 UTC's
(now `reference/`): cam0 at ~400 ms x gain 1 (test155's long exposure) instead of 66 ms x 8, and the board's view had
moved. Next run in the dark room, the view as in the reference.

DESIGN.md 5.3.21 "The dark room" (user 2026-11-18: "there is no lamp now, i think we should optimize better to shot
without additional light, only our led", "images still come noisy", "damn white balance needs to be tuned big time",
"room is dark now, based on that decision we should select dark profile and dominance of led lights in white balance",
"add specific tests for dark room please. light room is much easier case"). The probe frame with the LEDs off picks
the dark profile; its LED white-balance preset is corrected by the lit pictures themselves (wb.c `wb_measure`) until
the white ceiling is grey. Daylight and lamps: test151 (hand steps), test150.

## Setup

Product BL616 pair + product K230 image, full firmware with a network stored, USB power, the board lying still with
both cameras looking at the white ceiling (the measure assumes a mostly white scene: grey on average), **the room dark**
(lamps off, curtains closed: the first check must choose the LEDs, else the run fails at once on that check), the
server on the PC (its answers mocked: no net needed; the pictures are kept in `media\check`). No phone, no hand.

## Needs (build features and dependencies)

K230: job.c (`grab_lit`: the probe, the dark profile, the lit frame tapped for `wb_measure`), wb.c (`wb_measure`, the
LEDs' preset, `wb_keep`), vicap_cap.c (`cap_release_all`, the frame handed over), led_rtsmart.c. Server: check.go
(the pictures kept even with a mocked answer, `check-answer`). Runner: phone.py `check_answer`.

## Steps

1. `leak check` 6 times (`--shots N`), the server's answer mocked (`next` -1).
2. After each: the K230's `job: captured` line (LEDs or room light, exposure x gain per camera, LED time) and its `wb:
   LED frame` line (the measured colour, the gains moved); the two pictures fetched from the server and measured on
   the lit ceiling: R/G and B/G of the pixels above the 20th percentile and below clipping, the mean, the mean
   difference between neighbour pixels on the flat half (noise), p98-p2 (contrast), the Laplacian's variance at half
   size (sharpness: grain counts as detail), the steepest edges' slope per contrast after a 1.5 px blur (edge: blur
   lowers it, grain does not; pictures.py).
3. The last check's pictures against the **reference** (`reference/dark-led-cam0.jpg`, `-cam1.jpg`, Git LFS): the
   user's best so far, check 1795036810 of 2026-11-18 21:20 UTC (cam0 66 ms x gain 8, cam1 66 ms x 3.7, LEDs 270 ms;
   user 2026-11-19: "best pictures achieved so far", "store them in git and always tune cameras to match"). The same
   view is assumed: the run prints each camera's view likeness (thumbnail correlation) so a moved board is seen.
4. The fetched pictures deleted at the end; the harness clears the server's media folder (2 newest kept).

## Pass

Every check lit by the LEDs (the dark profile chosen); the white ceiling grey in the last 2 checks (R/G and B/G
0.90-1.10, both cameras) and steady (R/G of the last 3 within 0.03); brightness 90-120 in every picture; noise at most
0.50 grey levels between neighbour pixels on the flat half (the lamp-lit room 0.06 / 0.09 by the same measure,
2026-11-18 22:08 UTC). The check number from which the
colour is grey, the exposure x gain and the LED time recorded. Against the reference, each camera: edge at least 85 %
of the reference's (cam0 10.55, cam1 4.44; a 2 px blur reads 70 %), R/G and B/G within 0.05 of it (0.98/1.00,
1.04/0.99), noise at most its + 0.05 (0.45, 0.18).

## Result

2026-11-18 21:16-21:20 UTC, the room dark, the K230 just flashed (the presets learnt anew), 10 checks, the server's
answer mocked:
- Every check took the dark profile (LEDs, 270 ms each; the first 1672 ms: the AWB's one-time learning).
- The AWB's fresh LEDs' preset was near grey (R/G 0.83 / 0.92); `wb_measure` brought it to 0.98 / 1.04 by the 4th
  check and held it within 0.004 (B/G 1.00 / 0.98). Before (the old learnt preset, 21:04 UTC): R/G 0.29 / 0.32, cyan.
- Brightness 105-116 in every picture.
- Noise 0.45 (cam0, 66 ms x 8: the sensor's limit) / 0.18 (cam1, softer and hazier: blur reads as low noise, so this
  measure ranks a sharp picture worse). The user judged cam0 "very good for dark env": the limit is 0.50 from that.
- Sharpness (Laplacian variance) 13.0 / 3.4: camera 1 is the soft one.

Open: camera 1's lens dirty (its haze, 2026-11-18; the orange edge and the rainbow streak were the board facing the light, turned); a
scene that is not mostly white (the grey assumption); the long exposure at low gain (DESIGN.md 5.3.21) if the noise
must go lower.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: the K230 stays on (USB) | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 58 s automated (run.py, 2026-11-18), no setup | - | |
| Dark room: colour per check (R/G / B/G cam0, cam1) | 0.83/0.92 0.92/0.93, 0.92/0.97 0.99/0.97, 0.95/0.99 1.01/0.98, 0.96/0.99 1.02/0.98, then 0.97-0.98/0.99-1.00 1.03-1.04/0.98 to check 10; grey from check 3 (2026-11-18) | 0.90-1.10 | the white ceiling |
| Dark room: exposure x gain cam0 / cam1, LED time | 528.0 / 245.6 ms, LEDs 1672 ms; 528.0 / 245.6 ms, LEDs 270 ms; 528.0 / 245.6 ms, LEDs 271 ms; 528.0 / 245.6 ms, LEDs 270 ms; 528.0 / 245.6 ms, LEDs 270 ms; 528.0 / 245.6 ms, LEDs 270 ms; 528.0 / 245.6 ms, LEDs 270 ms; 528.0 / 245.6 ms, LEDs 270 ms; 528.0 / 245.6 ms, LEDs 271 ms; 528.0 / 245.6 ms, LEDs 270 ms | 66 ms x gain 2 at most (the long exposure open) | the K230's log |
| Dark room: noise / contrast / sharpness / edge (last check) | cam0 0.45 / 58 / 13.0 / 10.55; cam1 0.18 / 50 / 3.4 / 4.44 (2026-11-18, the reference) | noise <= 0.50 | |
| Speed / rate against the top | n/a: not a link test | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | n/a: on USB, the LED time is the cost (row above) | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | the LED time per check (row above) x the LEDs' current (test009) | - | |
| Per day | n/a: as 5.3.23's checks | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: test153 repeats the same check | no leak | |
| Image (sizes) | the K230 image built 2026-11-18 with wb_measure | minimal image (rule) | |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | wb_measure (K230) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the K230 stays on (USB power).

## Battery energy

The LED time per check is the dark profile's cost; a longer exposure raises it (DESIGN.md 5.3.21): recorded per run.
