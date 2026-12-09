# test156: the room's light signs per block: level, colour, flicker (whole product flow, product firmware)

Status: **host part PASS 12/12** (2026-11-19, flicker.c on made frames); the board part written, not run.

DESIGN.md 5.3.21 "Light profiles per block" and "Flicker" (user 2026-11-18: "we need more profiles", "it should be
split by blocks of image", "flickering is another aspect how can we separate lights", "start implementing it and add
test cases first"). The signs the light profiles and the KPU light estimator are built on: per block of the probe frame
(LEDs off) its level, its colour and its flicker; sent to the server in the shot line with every picture.

## Setup

On this machine: gcc (the host part). On the board: product BL616 pair + product K230 image with flicker.c, full
firmware, USB power, the server on the PC (answers mocked). The dark room for the automatic part; for the hand steps
a lamp of each kind at hand (a halogen or incandescent bulb, an LED lamp, a fluorescent tube if any) and the curtains.

## Needs (build features and dependencies)

K230: flicker.c (the measure), vicap_cap.c (the two short frames with the LEDs off), job.c (the probe, the shot line's
light fields). Server: check.go (the shot line kept). Runner: pictures.py.

## Steps

1. **Host** (`run.py --host`): flicker.c on made frames (tests/test156-light-signs/host/flicker_host.c): a scene full
   of row structure in steady light; a 100 Hz lamp at full size and at 320x240; 120 Hz at 15 fps (not seen,
   documented) and with frames 68.25 ms apart; a 2 kHz PWM LED lamp; a lamp on the left half only (the blocks); the
   exposure stepping between the frames; a dark room; high-gain noise at both sizes; a weak 100 Hz (3 %).
2. **Board, the dark room** (automatic): 3 checks: the shot line carries the light fields; the flicker probe says too
   dark to tell; the probe's cost in time.
3. **Board, by hand** (each a hand step, the runner says what to do): a halogen / incandescent lamp on (100 Hz
   expected, a few %); an LED lamp (steady, or its PWM frequency); a fluorescent tube (100 Hz, deep); daylight through
   the curtains (steady); a lamp lighting one side of the view only (only its blocks flicker).

## Pass

Host: every made case answered as its light was made. Board: the light fields in every shot line; the dark room "too
dark"; each lamp's flicker found at its frequency, daylight steady; one side lit: its blocks only; the probe within
~0.4 s (5-6 frames at 15 fps).

## Result

2026-11-19, host: 12/12. A 20 % deep 100 Hz lamp reads 35.5 % (the two frames' ratio sees the bands at two phases,
~1.7x); a 3 % one 5.2 % at 320x240; a lamp on the left half: left blocks >= 36 %, right <= 0.01 %; 120 Hz at 15 fps
reads nothing (8 whole cycles a frame: the bands stand still), found at a 68.25 ms frame. 0.5 s for all 12 cases on
this PC.

Open: the board part; 120 Hz (60 Hz mains) needs a frame time other than 1/15 s for the probe.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: the K230 stays on (USB) | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 116 s automated (run.py, 2026-11-18), no setup | - | |
| Flicker probe time per check | [332, 628] ms (the dark room) | ~0.4 s | the K230's log |
| Light fields per lamp (hz, strength, blocks) | **MISSING** | each lamp at its frequency | hand steps |
| Speed / rate against the top | n/a: not a link test | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | n/a: on USB | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | the probe's time x the K230's current (test102) | - | |
| Per day | n/a | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | n/a: test153 repeats the check | no leak | |
| Image (sizes) | the K230 image with flicker.c | minimal image (rule) | |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | flicker.c | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: the K230 stays on (USB power).

## Battery energy

The flicker probe's frames with the K230 on (~0.4 s a check): recorded per run.
