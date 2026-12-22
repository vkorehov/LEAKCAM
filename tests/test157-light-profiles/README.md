# test157: light profiles per block: the light map and the white balance per block (whole product flow, product firmware)

Status: **built, host part PASS 26/26 (2026-12-22, with the mixed light), board cases not run** (built 2026-11-19): lightmap.c's kinds, main kind and
per-block shift pass on this machine (host/lightmap_host.c); the K230 image with them is built, not flashed yet (the
PC with the server was off).

DESIGN.md 5.3.21 "Light profiles per block" and "The light estimator on the KPU" (user 2026-11-18: "we need more
profiles", "we should have more than four profiles and again it should be split by blocks of image", "daylight color
balance vs halogen lamps can be tricky, also leds of various temperatures, also gas lamp"). Every block of a picture
gets its light kind from the probe (level, colour, flicker: test156; later the KPU net): dark, dim, daylight, warm
lamp, cold lamp (flicker apart: it only tells a lamp from daylight; gas discharge is a cold or warm lamp, user
2026-11-19). The ISP gets the main kind's preset, the other blocks' colour is moved to their own kind's, the map goes
to the server (`kinds=`, a letter per block: d dark, m dim, s daylight, w warm, c cold).

## Setup

Product BL616 pair + product K230 image with the light map, full firmware, USB power, the server on the PC. The bench
room with: curtains (daylight), a halogen or incandescent bulb, LED lamps of 2700 K and 6500 K, a fluorescent tube if
any; the board's view of a white ceiling or wall plus something coloured.

## Needs (build features and dependencies)

K230: lightmap.c (kinds, main kind, shifts, applied to the UV plane), flicker.c, vicap_cap.c (light_blocks,
cap_flicker), job.c (the map, the calibration rounds, the per-block colour correction), wb.c (the kinds' presets,
wb.kinds). Server: check.go (the map kept, compared per block). Runner: pictures.py (per-block colour).

## Steps

On this machine first: `gcc -Wall -Wextra -O1 -I firmware/k230_app/common -o lightmap_host
tests/test157-light-profiles/host/lightmap_host.c firmware/k230_app/common/lightmap.c -lm && ./lightmap_host` (26 checks: the
nine lights as made probes, the shifts, our LEDs mixed with the room's light, the blend on a UV plane).

On the board: each case: the light set (by hand, the runner says which), 3 checks, the last one's map (shot line) and picture
measured per block (R/G, B/G of each block's lit pixels on the white surface).

| # | Light | Expected map | Expected picture |
|---|---|---|---|
| 1 | 100 % dark | every block `d` dark, LEDs on | grey in every block (the LEDs' preset, test154) |
| 2 | 70 % dark (a little room light) | `m` dim, LEDs on (the LEDs' and the room's presets mixed by share) | grey in every block, the same as case 1 within 0.03 |
| 3 | daylight only (curtains open, lamps off) | `s` daylight, steady, LEDs off | grey within 0.05 per block |
| 4 | halogen only | `w` warm, 100 Hz a few % | grey within 0.05 (not orange) |
| 5 | LED lamp 2700 K, then 6500 K | `w` warm, then `c` cold on PWM or `s` on steady current | grey within 0.05 in both |
| 6 | fluorescent tube | `c` cold (or `w` for a warm tube), 100 Hz deep | grey within 0.05, no green cast |
| 7 | daylight on one side, halogen on the other | the window's blocks `s`, the lamp's `w` | grey in both halves (one global balance would leave one side orange or blue) |
| 8 | a lamp switched on between two checks | the map changes in the lamp's blocks only | the server reads "light changed" there, not a scene change |
| 9 | the same light over 10 checks | the map the same | colours steady within 0.02 per block |

## Pass

Every case's map names its light where it shines; every block of the white surface grey within the case's limit; the
map steady in a steady light; a light change confined to its blocks. The probe's added time and the map's bytes in
the shot line recorded.

## Result

- Host (2026-12-22): 26/26: every light case's kind per block (warm judged with the probe's gains divided out: the
  same lamp warm under any preset), the main kind of a split room (daylight, the brighter
  half), the warm blocks' shift (bluer, less red), no shift without a preset, a step between halves blended at most
  1 a pixel; the LEDs mixed with daylight get the gains of the mix by the measured shares, a nearly dark room the LEDs'
  own, a room kind without a preset dim's.
- Board: not run.

Open: the thresholds (LK_DARK_LIGHT 5, LK_WARM_RB 1.6 (the bench lamp 2.35-2.6), LK_LAMP_FLICKER 1 %) are provisional until the light sessions;
the shift on the uncached UV plane of a native frame (2.5 MB) is untimed; a cool LED lamp on steady current reads as
daylight (the KPU net's job).

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: the K230 stays on (USB) | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | **MISSING** | - | |
| The map per light case | **MISSING** | the light named where it shines | |
| Colour per block per light case | **MISSING** | grey within 0.05 | |
| Speed / rate against the top | n/a: not a link test | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | n/a: on USB | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | the probe's and the correction's time x the K230's current | - | |
| Per day | n/a | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: test153 repeats the check | no leak | |
| Image (sizes) | n/a: not built | minimal image (rule) | |
| Compile flags | n/a: not built | smallest code (rule) | |
| Features over the minimal image | n/a: not built | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the K230 stays on (USB power).

## Battery energy

The probe's frames and the per-block correction with the K230 on: recorded per run.
