# test153: the check's answer sets the next wake: upload, wait, `DONE` over the UART, the BL616's RTC (whole product flow, product firmware)

Status: **USB part PASS, 12/12** (2026-11-18 22:24 UTC, run.py, ~2.5 min, the server's answers mocked); the battery
steps (RTC wake from HBN, the cut, a reset between) open.

DESIGN.md 5.3.30 (user, 2026-11-17: "board will wait for server answer having next wake period"; "after image upload
we should send new wake time immediately to bl616 try uart link perhaps"). The K230 uploads both pictures, waits for
the server's answer and sends `DONE,<cam0>,<cam1>,<next s>,<checkin s>` at once over the UART (5.4); the BL616 ACKs,
sets its RTC wake for the next pictures and its check-in interval from it, keeps `next` in HBN RAM with the other dues
(5.3.12) and, on battery with no follow-up within a minute, cuts the K230's power and sleeps. A follow-up within a
minute keeps the K230 on and `DONE` comes after the last of them. No answer: `DONE,noserver,noserver,n=-1,c=-1`, the BL616
keeps its own intervals.

## Setup

Product BL616 pair + product K230 image built for 5.3.30, the cell charged, USB-C 1 through the bench relay box (out
for the battery steps; skill leakcam-bench-relays), both consoles (BL616 on PR1; the K230 over the BL616's second CDC
port while on USB; on battery the BL616 log only, plus the server's log), the server on the PC with the check route
and a test switch that fixes its next answer (`next` 15 / 45 / 120 / -1, `checkin` 20 / 15, or no answer). `hbn off`
not sent: the BL616 sleeps between the events. No phone, no hand.

## Needs (build features and dependencies)

BL616 full: leak_check.c (`DONE` with `next` / `checkin`, the ACK, the cut, JOB_MAX_MS against the follow-ups),
hbn_sleep.c (the RTC due from `next`, kept in HBN RAM), presence.c (the check-in interval from `DONE`). K230: job.c
(the upload, the wait and its timeout, `DONE` the moment the answer arrives, follow-ups within a minute on the running
K230). Link: k230_link.h (`DONE`'s fields). Server: the check route (test152) and its answer switch.

## Steps

1. **The answer at once (USB):** `leak check`; the server answers `next` 120, `checkin` 20: the K230's `job: answer`
   line, then `DONE,sent,sent,n=120,c=20` on the BL616 within 50 ms (both consoles' timestamps), its ACK; the BL616's
   `leak` says the next check in 120 s, `presence` says `check-in every 20 s` before its next check-in.
2. **The RTC wake from `next` (battery):** USB-C 1 out; a check answered `next` 120: the K230 off right after DONE
   (`k230: off (leak check done)`), the BL616 in HBN; a K230 session with reason `rtc` 120 s +- 2 s after that DONE
   (the server's upload times), not on the leak-check interval.
3. **`next` -1 (battery):** answered -1: the next leak check at the next slot start (DESIGN.md 5.3.23; the slot length
   set short for the run with `PUT {"leakcheck":300}`), the check-ins on `checkin`.
4. **A follow-up within a minute (battery):** answered `next` 15, then 45, then -1: the K230 stays on through both
   follow-ups (no boot between, no `DONE` before the last), one `DONE` at the end, then off; the BL616's JOB_MAX_MS cap
   does not cut it mid-series (the cap counts from the last upload, or is raised: as built). The time the K230 was on.
5. **A later follow-up is a boot (battery):** answered `next` 120 from a running candidate: the K230 off, an RTC wake
   and a fresh boot for the follow-up 120 s later.
6. **A reset between the answer and the wake (battery):** answered `next` 120; 30 s later the BL616 reset (`reboot`
   on its console, the K230 off): the check-in and the follow-up still come on their times (`next` and `checkin`
   from HBN RAM: the wake at 120 s +- 2 s after the DONE, not "at once" and not the default interval). Then a
   power-loss case (cell out by hand, optional): the dues lost, the board starts as after a cold start (5.3.12).
7. **No server (battery):** the server stopped before a check: the K230 waits its 20 s timeout, `DONE,noserver,noserver,
   n=-1,c=-1`, off; the BL616 keeps its own leak-check and check-in intervals (from the last answer kept in HBN RAM);
   the next check-in fails and retries as today; the server back: the next check answered normally.
8. **A leak open: check-ins every 15 s (battery):** the server's leak opened (a wet probe check-in, or the test
   switch): the answers' `checkin` 15: the BL616 checks in every 15 s +- 1 s from the DONE / answer on, between them
   asleep (HBN, or the BLE wake mode where 5.3.13 says so); Not a leak: back on the normal interval at the next
   check-in.
9. **Repeated (leak test):** 8 checks on battery with `next` 120: the BL616's heap the same after each wake; the
   K230's `free` at each start; no TCP connection left (lwip lines).
10. **Timings and battery cost:** per check on battery: wake -> K230 READY -> capture done -> upload done -> answer ->
    `DONE` -> rails off, each from the logs; the K230's rails-on time; the energy per check with its upload from the
    rails-on time x test102's current (the meter when it can read the board alone), against the 5.3.30 estimate
    (+0.1-0.15 mAh on ~0.3 mAh); the energy of a candidate (15 s on + boots for 5 min, 25 min, 2 h) and of a leak's
    first day at 15 s check-ins (~240 mAh scaled, 5.3.30).

## Pass

`DONE` with the server's `next` / `checkin` reaches the BL616 within 50 ms of the answer; the BL616 wakes the K230 at
`next` (+- 2 s), takes `checkin` at once, keeps both through a BL616 reset; follow-ups within a minute without a new
boot or a cut; `noserver` keeps the BL616's own intervals; 15 s check-ins while a leak is open; no memory growth over 8
checks; every timing and the energy per check recorded.

## Result

2026-11-18, USB power, product BL616 pair + K230 image built for 5.3.30, the server's answers fixed per step
(`PUT /v1/devices/<id>/check-answer`, no real net):
- Answered at once: `DONE,sent,sent,n=-1,c=20` 1.5 s after `leak check` (capture, two JPEGs ~0.6 s, bridge,
  upload, answer); the BL616 took 20 s as its check-in interval at once.
- `next` 120: `DONE ..,n=120`, the BL616's next leak check in 120 s (RTC due set from it).
- `next` 15: the K230 stayed on, took the follow-up itself (`follow, slot -`) and sent a second DONE 16 s after
  the first; no new session.
- A 30 s judgement: the K230 waited (45 s on the bench PC), DONE after 30.9 s.
- No server: `DONE,noserver,noserver,n=-1,c=-1` after 26 s (the K230's connect tries), the check-in interval kept.
- 8 checks: all answered; the K230 program's heap flat, the BL616's free heap the same at the end (144.7 KB).
- Fixed on the way (HISTORY.md): the BL616's own check-in no longer takes the radio during a leak check.

Open: the battery steps 2, 5, 6 of the plan (RTC wake from HBN and the K230 off between, a reset between the
answer and the wake), step 8 (a leak's 15 s check-ins on battery), step 10 (energy per check), all with the relay
box; the real net's answer time is the PC's (~31 s a check, DESIGN.md 5.3.30), not this test's.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | **MISSING** | target (test022) | each RTC wake's boot |
| This part's boot share | **MISSING** | - | |
| Test run time | 119 s automated (run.py, 2026-11-18), no setup | - | |
| Answer -> DONE at the BL616 | CHECK -> DONE 6319 ms on the BL616; on the K230 upload + answer 554 ms of 6306 ms (capture, JPEGs, bridge, upload, the server's judgement) | 50 ms | both consoles |
| Check on battery: wake / READY / capture / upload / answer / DONE / rails off | on USB: CHECK -> DONE 913-20939 ms (median 1113); capture + JPEGs 611 ms, JPEGs 368321 / 209434 B; battery steps open | the answer within 5 s of the upload's end (DESIGN.md 5.3.30) | BL616 log + server log |
| RTC wake against `next` | **MISSING** | +- 2 s | |
| Speed / rate against the top | **MISSING**: the upload's Mbit/s against the bridge (27.5, test100) | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | **MISSING** (test102's figures until the board can be read alone) | floor (test031) | |
| Voltage under load (min) | **MISSING**: the K230's `;b=` during the upload | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | **MISSING**: a check with its upload; a candidate's follow-ups | ~0.3 + 0.1-0.15 mAh (DESIGN.md 5.3.12, 5.3.30) | |
| Per day | **MISSING**: 4 slot checks + 24 check-ins; a leak's first day at 15 s | ~3.75 mAh + uploads; ~240 mAh a leak day (5.3.23, 5.3.30) | ENERGY.txt line |
| Temperature die / board (start / peak / end) | **MISSING** | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** (8 checks) | no leak | |
| Image (sizes) | BL616 test firmware 1426720 B (2026-11-18, on the board at the run) | minimal image (rule) | |
| Compile flags | K230 kernel -O1 -g, -ffunction/-fdata-sections, --gc-sections; programs -Os -march=rv64imafdcv, sections + --gc-sections, strip, no LTO; BL616 test firmware -Os -g (SDK Kconfig default), no LTO (2026-11-18) | smallest code (rule) | |
| Features over the minimal image | `DONE` fields, the RTC due from `next` (BL616); the wait and DONE (K230) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

Each RTC wake for a later follow-up or slot pays a K230 boot (test022, test101); a follow-up within a minute does
not.

## Battery energy

The energy of a check with its upload, of a candidate's follow-ups and of a leak's 15 s day: this test's step 10,
into ENERGY.txt with test102's current.
