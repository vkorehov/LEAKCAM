# test103: Whole leak pipeline, end to end

Status: **planned (5.3.30), not run** (2026-11-17): rewritten for DESIGN.md 5.3.30 (the board takes and sends, the
server judges and answers with the next wake). Needs the K230 job built for 5.3.30 (test137), the server's check
route (test152) and the BL616's `DONE` handling (test153). The board-side plan (imgdiff, change net, history,
verdicts in the check-in) is in HISTORY.md.

The time from a leak-check wake (the slot's RTC wake, a wet probe, 85 %RH, or a follow-up the server asked for) to the
server's answer, and on a leak to the alert and the record (2 pictures + a 15 s video per camera), with everything
running together on battery. The parts are measured on their own elsewhere: K230 boot (test022, test101), the
pictures (test143), the upload (test100), the answer (test152), DONE -> RTC (test153).

## Setup

Product BL616 pair + product K230 image built for 5.3.30, on battery (USB-C 1 out by the relay box), both consoles
recorded with timestamps (`console_record.py`), the server on the PC with the real check pipeline (long-gap net,
follow-ups, series net, the water judge) and the bench phone with the app for the alert. A wet cloth for the water
case (hand step `wet`), the probe for the probe case (hand step).

## Needs (build features and dependencies)

BL616 full: leak_check.c (the wake, the session, `DONE` with `next` / `checkin`, the cut), hbn_sleep.c (the RTC wake
from `next`). K230: job.c (capture, EXIF, upload, the wait, DONE), the leak record (capture kind `leak`). Server: the
check route and its pipeline, alert.go (the leak, FCM), media. App: the alert.

## Steps

1. **A plain slot check:** the RTC wake at a slot start -> K230 READY -> WAKE -> capture both cameras -> EXIF ->
   upload -> the server's usable test, long net -> answer (`next` -1, `checkin`) -> `DONE` -> the BL616 sets its RTC
   wake and interval -> rails off -> HBN: a timestamp at every step on both consoles and the server's log.
2. **A candidate:** an object put in view between two slots: the answer asks `next` 15 -> the K230 stays on, the
   follow-up 15 s later, then `next` 60 (within a minute: still on? as DESIGN.md 5.3.30 decides), then 300 -> `DONE`,
   rails off, the RTC wake 5 min later, the K230 boots for it; each upload's answer time; the series net's verdict
   (an object: judged once, becomes the "before"), no leak.
3. **Water:** a wet cloth in view: the same follow-ups, the series net says "changing size in place", the judge says
   water -> the leak opens -> the alert on the phone; the record (4 pictures, 2 videos) asked in the answer and taken
   by the K230; the check-ins every 15 s from then (test152). Timestamps: wake -> first upload -> leak opened -> alert
   on the phone -> first picture and video at the phone.
4. **A wet probe:** ACOMP1 below 1.10 V with nothing in view: the probe's leak opens on the BL616's check-in at once;
   the K230's check uploads as in step 1; the alert's time.
5. **No server:** the server stopped: `DONE,noserver,noserver,n=-1,c=-1`, the BL616 keeps its own intervals, the
   pictures dropped; the probe case still raises the leak at the next reachable check-in (5.3.6).
6. **Battery cost** of each path: with test102's current, the energy of a plain check, a candidate with its follow-ups,
   and a leak with its record.

## Pass

Recorded timeline per path; the longest step named; the answer within 5 s of the upload's end (DESIGN.md 5.3.30);
water -> alert on the phone within what the user expects (the follow-ups' 15 s + 1 min + 5 min set the floor: to be
agreed); no K230 on-time beyond the follow-ups asked.

## Result

Not run.

## Metrics (**MISSING** on every run: skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median of 5) | **MISSING** | target (test022) | longest step: |
| This part's boot share | **MISSING** | - | |
| Test run time | **MISSING** | - | setup (flashing, plugging, waiting) separately |
| Wake -> upload -> answer -> DONE -> rails off | **MISSING** | answer within 5 s of the upload's end | per path, both consoles + server log |
| Water in view -> alert on the phone | **MISSING** | - | follow-ups included |
| Current idle / during (min / avg / peak) | **MISSING** | floor (test031) | test102 |
| Voltage under load (min) | **MISSING** | cell protection ~2.4 V (bug-004) | the K230's reading in the check |
| Power, energy per operation | **MISSING**: plain check / candidate / leak with its record | ~0.3 mAh + 0.1-0.15 mAh for the upload (DESIGN.md 5.3.12, 5.3.30 estimates) | |
| Per day | **MISSING** | ENERGY.txt line | 4 slot checks a day (5.3.23) |
| Temperature die / board (start / peak / end) | **MISSING** | K230 limit (datasheet) | chip_temp, AHT20 |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** | no leak; budget (DESIGN.md) | over >= 8 checks |
| Image (sizes) | **MISSING** | minimal image (rule) | the image this run used |
| Compile flags | **MISSING** | smallest code (rule) | |
| Features over the minimal image | **MISSING**: this test's Needs built on test008's floor | test008 floor | bytes, boot ms, RAM, current |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test (test builds use the default flags: user, 2026-10-29) | the faster one stays | |

## Boot time

Boot share of each path (test022); a follow-up later than a minute pays a boot.

## Battery energy

Energy per plain check (wake to `DONE` and power-off, the upload included), per candidate (its follow-ups) and per
leak event (to the record uploaded).
