# test155: the long exposure in the dark: the frame stretched, time before gain, the optimum (whole product flow, product firmware)

Status: **written, not run** (2026-11-18).

DESIGN.md 5.3.21 "Exposure in the dark: long and low gain, the frame rate sacrificed" (decided 2026-11-18; user: "of
course do it", "leak decision we decide by pictures, so rise exposure to optimum", "in dark environments it is
acceptable to sacrifice framerate in favour of recognizable picture", "probably recording video always is cheap? then
do it just with reduced framerate for dark mode", "add as decided to design, and add test cases for that"). The
OV5647's frame follows the exposure from 66 ms (15 fps) up to ~1.04 s (install.sh, rtsmart/patches/
ov5647_long_exposure.py); the K230's exposure takes time first, then gain, up to `cap_t_max` (cap.h CAP_T_LONG, the
test token `tmax=<ms>`).

## Setup

Product BL616 pair + product K230 image with the patch, full firmware, USB power, the board still, **the room dark**
(the dark profile in every check), the server on the PC (answers mocked; the pictures and their shot lines kept). No
phone, no hand.

## Needs (build features and dependencies)

K230: ov5647_long_exposure.py (the driver patch), cap.h (`cap_t_max`, CAP_FRAME_TIMEOUT_MS), vicap_cap.c
(set_exposure: time first), job.c (`tmax=`, the X-Cam<N>-Shot line, grab_lit, the video stream). Server: check.go
(the `.shot` kept), the capture route. Runner: pictures.py.

## Steps

1. For each longest time 66, 264, 528, 1000 ms (`echo tmax=<ms> /sdcard/leakcam/sim`): 3 leak checks (the exposure
   settles on the new limit), the last one's pictures fetched with their shot lines and measured (pictures.py:
   noise, sharpness, brightness, colour), its LED time and CHECK -> DONE time read.
2. A 15 s video in the dark at the default (528 ms), asked as the app does (`POST /capture {"kind":"video"}`, then
   `presence now`): it completes; its frames per camera and the exposure from the K230's stream lines.
3. `rm /sdcard/leakcam/sim`: the defaults back.

## Pass

Every check answered with both shot lines; every one in the dark profile; at 264 ms and longer a camera's time goes
past 66 ms (the frame stretches); a gain over 1 only with the time at its limit (time before gain); brightness 90-120
and colour grey (0.90-1.10) at every limit; camera 0's noise at the longest limit at most 0.6 x its noise at 66 ms;
every check within the BL616's 75 s; the dark video completes with at least 5 frames per camera. The optimum (least
noise per LED time) recorded; CAP_T_LONG set from it.

## Result

Not run yet.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: the K230 stays on (USB) | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 121 s automated (run.py, 2026-11-18), no setup | - | |
| Long exposure per limit (time x gain, LED time, noise, sharpness, check time) | **MISSING** | noise <= 0.6 x at 66 ms | the shot lines + pictures.py |
| Dark video at 528 ms | 23 s to SENT, frames {0: 44, 1: 44}, exposure {0: 350.8, 1: 331.8} ms | completes, >= 5 frames | |
| Speed / rate against the top | the frame rate in the dark (row above) | 15 fps up to 66 ms | |
| Current idle / during (min / avg / peak) | n/a: on USB; the LED time is the cost (rows above) | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | the LED time per check (rows above) x the LEDs' current (test009) | - | |
| Per day | n/a: as 5.3.23's checks | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: test153 repeats the check | no leak | |
| Image (sizes) | the K230 image of 2026-11-18 with the long exposure patch | minimal image (rule) | |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | the ov5647 patch; `tmax=` (test token) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the K230 stays on (USB power).

## Battery energy

The dark check's LED time grows with the exposure (~270 ms at 66 ms; ~1.6-2.1 s expected at 528 ms): recorded per
limit; the optimum weighs it against the noise.
