# test150: the exposure follows the light in every stream; the white balance has two kept presets (camera, product K230 image)

Status: **pass, 40/40** (2026-11-14 11:31 UTC, run.py: 19 host checks, 21 on the board; on USB power, the server on
the PC, no phone; the brightness target 105, band 95-115).

DESIGN.md 5.3.21 (user, 2026-11-14: "exposure should be still dynamic and adapting even during video streaming, have
you tested exposure adapts during streaming video? add such cases please", "maybe we should not recalibrate white
balance all the time? only exposure", "keep two presets one with led lighting and another with native lighting",
"make it very slowly adjusting or fixed", "add all test cases for both"). The white balance is no longer the ISP's
free-running automatic: one preset for the LEDs' light (fixed once learnt) and one for the room's (following the
automatic very slowly), the same for both cameras; since 2026-11-19 one per light kind (dark, dim: the LEDs'; daylight,
warm, cold: the room's; DESIGN.md 5.3.21), kept in `/sdcard/leakcam/wb.kinds`. The exposure follows the
light in every stream: a focus / live session and a 15 s video, both cameras.

## Setup

Two parts. **Host** (this machine, no board): `firmware/k230_app/common/wb.c` built with stand-ins for the three ISP library
functions it wraps (`host/wb_host.c`); the "automatic white balance" is the test calling the wrappers as the library
does. This covers what the bench cannot make without a hand: a room whose light changes colour over minutes.
**Board:** product BL616 pair + product K230 image, the full firmware with a network stored, on USB power at the
bench, the server on the PC; no hand, no phone. Videos and photos are asked at the server as the app does; the
lighting (`lit=led` / `lit=room`) and the exposure kick (`kick=<n>`: each camera's exposure set to a quarter at
stream frame n, as if the light fell to a quarter) are test tokens in the K230's `/sdcard/leakcam/sim`.

## Steps

Host (`run.py --host` runs only these):

- no preset: each camera gets the automatic's own gains; gains that keep moving teach nothing;
- steady for 4 rounds on both cameras: the room's preset is their mean, both cameras the same, the first one's matrix;
- the LEDs' preset is learnt apart, and stays through 3000 rounds of other gains from the automatic;
- LEDs off / on: that lighting's preset on both cameras at once;
- the room's light changes (red +20 %): less than 1 % after a shot's 5 rounds, 55-70 % after 255 rounds, there after
  1755; the LEDs' preset did not move;
- an LED preset calibrated to grey by lit frames (wb_measure): each step on both cameras at once, grey within 8 frames
  at a 1:1 colour answer (the job's WB_CAL_ROUNDS), then still; a room kind is never moved by the pictures;
- the kinds apart: a warm lamp learns its own preset, daylight's stays; the table and wb_gains per kind; the file one
  line per kind (5);
- a new start reads the presets from the file and uses them from the first round (the dark one marked calibrated);
- a room kind takes only gains that fit its light: a kept daylight preset with a lamp's gains is dropped, an evening of
  lamp light under the name daylight moves nothing, nor daylight under the name warm (2026-12-22; host 44/44).

Board:

1. **No presets** (the file removed, the K230 restarted): a video under the LEDs learns the LEDs' preset, a video in
   the room's light the room's; the file holds both. A steady stream's exposure does not hunt (at most 2 steps per
   camera in 15 s), its brightness in the band 95-115.
2. **A new start** reads both; the first lit shot gets the LEDs' preset as the LEDs go on.
3. **Colours from shot to shot:** two photos under the LEDs, two in the room's light: each camera's red/green and
   blue/green the same within 0.03.
4. **A kicked video:** both cameras' exposure set to a quarter at frame 22: steps follow, the brightness is back in
   the band at the end, the exposures within 40 % of the ones before.
5. **A kicked live session** (frame 42): the same, for the shown camera and the hidden one.

## Pass

Both presets are learnt once, kept, read at a new start and the same for both cameras; the LEDs' never moves, the
room's only slowly; a light change in mid-stream is followed by both cameras' exposure, in a video and in a live
session, without hunting when the light is steady.

## Result

2026-11-14 11:31 UTC: 40/40 with the brightness target 105 and the band 95-115 (user: "we want perfect exposure",
"better to keep pictures on lighter side"): steady 15 s streams at 97-104 with 0 exposure steps; after the kick to a
quarter (brightness 36-47) two steps, at 3 and 8 frames, and both cameras at 99-103 at the end, in the video and in the
live session. Below: the run of 10:55 UTC with the earlier target 90 and band 67-117.

2026-11-14 10:55 UTC: 40/40.

- **Presets:** learnt by the first check after the file was removed (the room's on its first frames, the LEDs' in
  its lit shot), written, read at the next start, set as the LEDs go on. Room: red 1472, blue 1676; LEDs: red 1551,
  blue 1622 (1024 = 1.0). Under the LEDs the automatic wanted 1540/1625 for one camera and 1458/1688 for the other:
  both got the preset.
- **Colours from shot to shot:** within 0.02 in both lightings (red/green, blue/green of each camera).
- **Exposure in a steady stream:** 0 steps in a 15 s video, brightness 92-103.
- **Exposure after the kick (to a quarter):** video: kicked at frame 22, steps at frames 25 and 30, brightness 33 ->
  57 -> 80 (in the band from frame 31: 0.6 s at 15 fps); live session: kicked at frame 42, steps at 45 and 50, both
  cameras, the hidden one too. The exposure rests where the brightness is in the band (67-117), not at its old
  value: 64.7 ms for 82.0 ms before.
- **Found on the way:** a server fault (a Stop sent with no session running ended the next live session at once),
  a firmware crash of the BL616's `mem` command in the first seconds after a boot, and four faults of this test
  itself (HISTORY.md).

## Needs (build features and dependencies)

K230: wb.c (the presets; `--wrap` of the three libisp setters in rtsmart/Makefile), vicap_cap.c (`cap_stream`'s
follow, `cap_kick_frame`), job.c (stream_begin / stream_end, the `kick=` and `lit=` tokens, wb_keep after a video).
Host: gcc. Python: Pillow, numpy (the pictures' colours). Server: capture (photo, video), focus session.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | n/a: test021 | test021 | |
| This part's boot share | n/a | - | |
| Test run time | 442 s automated (run.py, 2026-11-14), no setup | - | |
| Current idle / during | n/a: no meter | floor (test031) | |
| Memory BL616 / K230 (start / min / end), leak | n/a: a camera test; the K230 app's memory in test147 / test148 | test008 | |
| Image (sizes) | n/a | minimal image (rule) | |
| Speed / rate against the top | n/a: the rows below | - | |
| Exposure follow | back in the band (95-115) 9 frames after the kick (0.6 s): brightness 36-47 -> 79-94 -> 99-103, steps 3 and 8 frames after it; video and live session, both cameras; a steady stream 0 steps | back in the band within 2 s | |
| White balance presets | room: red 1472 blue 1676; LEDs: red 1551 blue 1622 (1024 = 1.0); learnt in one check (~14 lit frames) | - | |
| Colours, lit=led | shot 1: bottom r/g 0.96 b/g 0.96, top 0.88 / 1.05; shot 2: bottom 0.95 / 0.97, top 0.88 / 1.05 | the same from shot to shot (0.03) | |
| Colours, lit=room | shot 1: bottom r/g 0.93 b/g 1.01, top 1.03 / 0.97; shot 2: bottom 0.95 / 1.01, top 1.04 / 0.97 | the same from shot to shot (0.03) | |
| Voltage under load (min) | n/a: no meter | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: no meter | - | |
| Per day | n/a: no meter | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | n/a: test140 | K230 limit (datasheet) | |
| Compile flags | BL616 -Os -g, K230 app -O2 | smallest code (rule) | |
| Features over the minimal image | wb.c presets, cap_stream follow, job.c `kick=` | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |
