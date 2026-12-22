# test144: lighting changes against real changes (the server's long-gap net, host, real frames)

Status: **planned (5.3.30), not run** (2026-11-17): the comparison moved to the server (DESIGN.md 5.3.30), so this
test now judges the server's long-gap change net on the same pairs. The board-side measurement (the K230's imgdiff:
REAL 16/16, LIGHT false alarms 23/30, 2026-11-12) is in HISTORY.md and is the figure to beat.

Why (user 2026-11-12): the board shoots in the room's light when it is enough (the LEDs only when it is too dark). A
room-lit picture compared with an earlier one sees daylight, lamps and shadows move: those must not be leaks, and a
puddle must never be taken for a shadow. Since 5.3.30 the server compares each uploaded picture with the slot's
"before" (`media/base/<device>-cam<N>-<HHMM>-led.jpg` or `-room.jpg`, the same LED state: DESIGN.md 5.3.35): `light` only renews the "before", a change that is not light is a
candidate and gets follow-ups (test152).

## Setup

Host only (this machine or the PC): the server's long-gap net as the server runs it (leakcam-ml/step4-change-long-train,
first `model_server_dinov2.py`, ML.txt 4.11), Python with the ML project's environment. The frames: `frames/` (the
bench scene, both cameras, LED-lit and room-lit, 2026-11-12) plus new sets taken through the product's photo path
(`capture_frames.py`, the board on USB power) at other times of the day.

## Needs (build features and dependencies)

`capture_frames.py` (the board's photo path, the `lit=led` / `lit=room` test token: still in job.c's capture),
`lightsep.py` changed to run the server net instead of the K230's imgdiff.c, the server net's model file. No board
code is judged here.

## Steps

1. `capture_frames.py`: the bench scene through the product's photo path, both cameras, `lit=led` and `lit=room` ->
   `frames/<UTC>_<led|room>_cam<N>.jpg`; more sets over a day (morning, noon, evening, lamp on).
2. `lightsep.py`: the same pairs as 2026-11-12 (SAME: itself, noise; LIGHT: gain, gamma, gradients, soft and hard
   shadow, the real LED <-> room pair; REAL: object, puddle with reflections, wet-floor darkening with a hard edge, a
   water streak) through the server's long-gap net: the per-class verdicts (`light` / change) and the change map's
   cells against the drawn change.
3. The real day's pairs: each set against the same slot's earlier set (as the server compares), and across slots
   (to show why the slots exist).
4. Every server-net candidate (DESIGN.md 5.3.30's list) on the same pairs, several seeds; the table beside imgdiff's.

## Pass

Every REAL pair a change and every SAME pair unchanged (no missed leak, no alarm on nothing); LIGHT false alarms 0 on
this set (the target the board's imgdiff missed: 23/30); the answer time per pair within the server's 5 s budget.

## Result

Not run under 5.3.30. The board-side baseline (imgdiff, 2026-11-12): REAL 16/16, LIGHT false alarms 23/30, the
texture feature alone not usable (wet floor = shadow): HISTORY.md.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | n/a: a host test (step 1 uses the running board) | test022 | |
| This part's boot share | n/a: nothing at boot | - | |
| Test run time | **MISSING** | - | |
| Speed / rate against the top | **MISSING**: the net's time per pair on the server's machine | the answer within 5 s (DESIGN.md 5.3.30) | |
| Confusion: REAL / LIGHT / SAME | **MISSING** | REAL 100 %, LIGHT 0, SAME 0 (imgdiff: 16/16, 23/30, 0/8) | |
| Current idle / during | n/a: host | floor (test031) | |
| Voltage under load (min) | n/a: host | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: host | - | |
| Per day | n/a: host | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | n/a: host | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | n/a: host (the board's photos: test143) | no leak | |
| Image (sizes) | n/a: host | minimal image (rule) | |
| Compile flags | n/a: host (Python) | smallest code (rule) | |
| Features over the minimal image | the job's `lit=led` / `lit=room` test token (job.c) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: host.

## Battery energy

n/a: host; the board's cost is the upload (test102).
