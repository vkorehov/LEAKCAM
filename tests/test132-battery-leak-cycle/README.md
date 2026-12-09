# test132: the leak checks on battery (whole product flow, product firmware)

Status: **planned (5.3.30), not run** (2026-11-17): steps 0-2 rewritten for DESIGN.md 5.3.30 (`DONE` carries the
upload results and the server's `next` / `checkin`, no verdicts). The board-side version passed 11/11 on 2026-11-08
(`DONE changed,same`; rails on 1305 ms per check measured on it): HISTORY.md. The probe steps need a hand (or the relay box's probe
line when it exists).

DESIGN.md 5.3.12 (user, 2026-11-07): on battery the full firmware powers the K230 only for a leak check: the RTC's
check on the server's `leakcheck` interval (default a day) and a wet probe at once (ACOMP1 below 1.10 V). The K230's job
takes and uploads both cameras' pictures, waits for the server's answer and sends `DONE,<cam0>,<cam1>,<next s>,
<checkin s>` (5.3.30); the BL616 sets its RTC wake and check-in interval from it and cuts the K230's power (no
follow-up within a minute). A wet probe still checks in at once (the probe's leak needs no server judgement).

## Setup

Product BL616 pair + product K230 image, cell charged; USB-C 1 on the bench at the start (the K230 on), the BL616
console on its own port (stays plugged); the server on the Pi (bench check-in 60 s). No phone.

## Steps

0. On USB: the server's check route set to answer `next` 300 (a test switch, test137), so the run does not wait
   for a slot.
1. **USB-C 1 out (relay box).** The battery read by the running K230 at once, the K230 off, the server's `chg` 0 at once.
2. **The RTC's check on battery:** leak check interval 60 s (PUT): a K230 session `rtc`, both pictures at the server,
   `DONE,sent,sent,n=300,c=<checkin>`, the K230 off right after DONE (`k230: off (leak check done)`, its rails-on time
   including the upload and the wait), the BL616's next leak-check wake 300 s on (`leak` says so), the check-in's
   `job=sent,sent`, `ks` >= 1, `klast` 1.
3. **Hand: the probe wet:** `leak: probe wet`, a K230 session `leak` (pictures uploaded), DONE, the K230 off; the
   server's `probe` below 1100 mV at once; the answers' `checkin` 15 s (the leak open, 5.3.30) and the BL616 checking
   in every 15 s from DONE on.
4. **Hand: the probe dry:** `leak` says dry.
5. **USB-C 1 back (relay box):** the server's `chg` 1 at once, the K230 on again (USB).
6. (With the HBN step) the sleep between the events: the sleep current, the RTC wake for the check-in and the leak
   check, the probe wake from HBN; the day's energy against DESIGN.md 5.3.12's ~2.85 mAh.

## Pass

On battery the K230 runs only for each check (capture, upload, the answer) and goes off right after its DONE; the
BL616 takes its next wake from DONE; a wet probe reaches the server at once and the leak's 15 s check-ins follow.

## Needs (build features and dependencies)

BL616 full: leak_check.c (probe ACOMP1, the RTC check, the power cut after DONE, the 60 s cap), usb_full.c (the unplug
edge, no cut while a check runs). K230: job.c (capture, upload, wait, DONE). Server: intervals, the check route (test152), job/jago, LeakSteps.
The HBN sleep and its wakes (test141).

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | **MISSING** | test022 | the K230's boot inside each check |
| This part's boot share | **MISSING** | - | |
| Test run time | 542 s automated (run.py, 2026-11-07), no setup | - | |
| Battery leak check: rails on | **MISSING** (with the upload and the wait; board-side job 1305 ms: HISTORY.md) | - | power-on -> off after DONE |
| Current idle / during | **MISSING** | floor (test031) | the cell lead meter, if available (no scope, bench limits) |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** | no leak | |
| Image (sizes) | n/a: see test137 | minimal image (rule) | |
| Speed / rate against the top | **MISSING** | SPEEDS.txt | |
| Voltage under load (min) | **MISSING** | cell protection ~2.4 V (bug-004) | the K230's reading in the check |
| Power, energy per operation | **MISSING** | - | per leak check |
| Per day | **MISSING** | ENERGY.txt line | with the HBN step |
| Temperature die / board (start / peak / end) | n/a: ~1 s sessions | K230 limit (datasheet) | |
| Compile flags | BL616 -Os -g; K230 program -Os | smallest code (rule) | |
| Features over the minimal image | leak_check.c, the session's power cut | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |
