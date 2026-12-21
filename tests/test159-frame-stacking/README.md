# test159: several short frames averaged per shot: less grain, the same sharpness (whole product flow, product firmware)

Status: **host PASS 8/8; board: no stacking - the media memory holds no second frame** (2026-11-19).

DESIGN.md 5.3.21 "Several short frames" (user 2026-11-19: "very good points add to design and implement test cases
for this"). A shot's frame as the mean of N frames of the same exposure (the K230 test token `stack=<n>`, 1-8): the
grain falls by 1 / sqrt(N) (4 frames: half), so a lower gain or a short exposure gives a clean picture without the
long exposure's shake blur. Exposure and averaging cannot undo defocus (DESIGN.md 5.3.17's hyperfocal point does).

## Setup

Host: gcc on this machine. Board: product BL616 pair + product K230 image with `stack=` (2026-11-19), full firmware,
USB power, the server on the PC (its answers mocked: no judging, no alarm). The bench as it is; the board does not
move during the run.

## Needs (build features and dependencies)

K230: stack.c, stack.h (the running mean), vicap_cap.c (`cap_stack_all`, `cap_grab_all`'s held frame), cap.h, job.c
(`sim_curve` `stack=`, grab_lit, the shot line's `stack=`). Runner: pictures.py (`sim_tokens`, `shoot`, `measure`,
`lamp_bits`), phone.py `check_answer`.

## Steps

1. Host: `gcc -Wall -Wextra -O1 -I firmware/k230_app/common -o stack_host tests/test159-frame-stacking/host/stack_host.c
   firmware/k230_app/common/stack.c -lm && ./stack_host`: exact rounding for every sum (k 2-8, both rounding ways), identical
   frames unchanged, the grain of made noise (sigma 8) at 1 / sqrt(k), the running mean within 2.2 levels of the
   exact one (the bound of 0.5 a step) and without bias in luma, U and V, k out of range ignored.
2. Board: `tests/test159-frame-stacking/run.py`: the same setting (target 105, at most 66 ms) with the room's light
   (`lit=room`) at 1, 4, 8 frames and with the LEDs (`lit=led`) at 1, 4; one leak check each, both pictures measured
   on the room's blocks; the pictures deleted, the defaults written back.

## Pass

Host: every check. Board: both pictures every case; each shot line says its `stack=`; for N frames each camera's
noise at most 1.3 / sqrt(N) of the one-frame noise, and its edge at least 85 % of the one-frame edge.

## Result

Host (2026-11-19): 8/8: 0 of 917504 sums off; sigma 5.68 / 4.04 / 2.89 for 2 / 4 / 8 frames (8 / sqrt(k): 5.66 /
4.00 / 2.83); worst 2 levels off the exact mean, bias 0.001 (U 0.001, V 0.002). Board (08:08 UTC): every shot comes, none
stacks: the channel's 2 output buffers (one held, one the ISP's) give no second frame, and a third does not fit the
media memory (73 MB, 0.5 MB free with two videos). The ISP's 3DNR (hardware frame averaging) is the next way.

Open: the ISP's own denoise can go down when frames are averaged (an ISP setting, to be measured); a median (would
also drop a passing flicker) needs every frame kept: not with ~7 MB of heap.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: the K230 stays on (USB) | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 127 s automated (run.py, 2026-11-19), no setup | - | |
| Check time, room 4 frames | 3.1 s against 5.3 s | - | against one frame |
| Check time, room 8 frames | 2.5 s against 5.3 s | - | |
| Check time, led 4 frames | 2.0 s against 3.3 s | - | the LEDs on longer |
| Speed / rate against the top | n/a: not a link test | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | n/a: on USB | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: the LED time per shot is in its shot line | - | |
| Per day | n/a: a bench test | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: no heap used (the mean kept in the held frame) | no leak | |
| Image (sizes) | the K230 image with stack= (2026-11-19 07:44 UTC build) | minimal image (rule) | |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | stack.c (one loop) and cap_stack_all | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the K230 stays on (USB power).

## Battery energy

n/a: on USB; N frames keep the LEDs on N - 1 frame periods longer (the shot line's `led=`).
