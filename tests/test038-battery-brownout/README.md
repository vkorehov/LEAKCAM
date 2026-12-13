# test038: battery discharge to the cell's own protection (no firmware cutoff)

Status: **partial**: the chain parts that stay (VBAT logged by the K230 under load, the supervised session, the BL616
watchdog) work (2026-10-23); the sweep with a bench supply is not run, deferred to the second board (user, 2026-10-31).
The firmware cutoff and lockout this test was written for were dropped on 2026-12-09 (user: "remove this mechanism",
"let it just run, absence of presence will send notification to user"); their runs are in HISTORY.md.

The board never stops itself for its battery (DESIGN.md 5.3.1). The BQ24072 has no discharge cutoff (bug-004,
accepted): the cell's protection board (~2.4 V) ends the charge, and the BL616's brown-out (2.40 V, test124) keeps it
from running erratically on the way down. The K230 reads VBAT (test023) and reports it in every session; the user
learns of a flat cell from the reported level and the missing check-ins.

## Setup

A bench supply in place of the cell (JB1, current limit 1 A, start 4.2 V), USB-C 1 out (the charger would feed the
supply); meter on VBAT (C15) and the supply current. Clip leads cost ~0.5 ohm (cat feeder, 2026-11-27 and 12-09):
judge by the board's own reading under load, not the supply's display. K230 bench `bat_watch [log_s]` (VBAT from
ADC_1 averaged over 64, logged, with the GPIO2 heartbeat) on the K230 console `/dev/ttyACM1` (test039); BL616
`pt_session <boot_ms> watch <stop_ms>` (a supervised session that keeps the rails on while the heartbeat runs).

## Needs (build features and dependencies)

BL616 power path, K230 ADC + agent (WAKE ACK); bench firmware `bat_watch`, `pt_session ... watch`.

(What this test uses; the union over all tests is the feature set the minimal image keeps.)

## Steps

1. Sweep down in 50 mV steps from 3.6 V with sessions running: the reported VBAT against the meter (error, test023);
   where the K230's session fails (resets, upload or capture errors) and where the BL616 browns out.
2. Down to 2.5, 2.0, 1.6 V: U5's output, the BL616's reset (restarts cleanly or latches up), no NAND write damaged
   (test028).
3. Slow ramp back up from 1.6 V to 3.7 V without USB: the BL616 boots once and runs normally.
4. Load dip: a session start (Wi-Fi + LEDs) at 3.15 V rest: the sag under load.
5. Where does the drain really stop (the cell's protection, ~2.4 V; the BQ24072 specifies BAT -> OUT only above 3 V)?
   Setup firmware asleep, no USB: supply down in 100 mV steps from 3.0 V to 1.0 V; at each step the supply current,
   OUT, 3V3_SLEEP and BAT - OUT; then the real cell from full to its protection's cut.

## Pass

No latch-up or NAND damage down to 1.6 V and back; the board starts normally when the voltage returns; the reported
VBAT within the meter's +-50 mV.

## Result

- BL616 watchdog (8 s reset, fed every 1 s by a top-priority task) recovers a hang: shell back after 12.9 s, boot
  says "reset by the watchdog" (2026-10-23, `pt_hang`).
- USB-C 1 plugged mid-session (K230 on): PGOOD low at once, charging (2026-10-23 16:27).
- Open: steps 1-5 need the bench supply run.
- Reference from the cat-feeder (not a run of this test): the BL616 with U5 checked in over Wi-Fi down to 2.0 V on
  the battery plug, 3V3_SLEEP at 3.34 V, and was silent at 1.9 V (measured 2026-12-13 on the cat-feeder's V1 board, the same BL616 + U5 TPS63802 circuit, a bench supply on short leads in place of the cell, no USB power (cat-feeder bugs/bug-001, tests/test021)). On LEAKCAM the K230's rails stop far
  above that; where they do is this test's sweep.
- Open: the BL616 dropped off USB at 10:47:55 on 2026-10-23 while awake in its shell; cause not found (the watchdog
  now resets a hang and the boot line tells which).

## Metrics (**MISSING** on every run: skill leakcam-test-metrics)

Probes: current - lab supply in place of the cell, its current; voltage - VBAT C15.1, BAT C11.1, 3V3_SLEEP (U5 output) while ramping.

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median of 5) | **MISSING** | target (test022) | longest step: |
| This part's boot share | **MISSING** | - | |
| Test run time | **MISSING** | - | setup (flashing, plugging, waiting) separately |
| Where the session fails / the BL616 browns out (V at the board) | **MISSING** | the cell protection ~2.4 V | step 1 |
| Current idle / during (min / avg / peak) | n/a: no battery measurements (user, 2026-10-30); the chain's thresholds are voltages (lab supply) | floor (test031) | USB-C 1 VBUS meter, D1 off; VBAT at C15 |
| Voltage under load (min) | **MISSING** | cell protection ~2.4 V (bug-004) | at the probes above |
| Power, energy per operation | **MISSING** | - | scripts/energy.py |
| Per day | **MISSING** | ENERGY.txt line | n per day |
| Temperature die / board (start / peak / end) | **MISSING** | K230 limit (datasheet) | chip_temp, AHT20 |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** | no leak; budget (DESIGN.md) | BL616 `mem`, K230 `free`; repeated operations: mem_leak.py over >= 8 cycles (skill leakcam-test-metrics 5b) |
| Image (sizes) | **MISSING** | minimal image (rule) | the image this run used |
| Compile flags | **MISSING** | smallest code (rule) | |
| Features over the minimal image | **MISSING**: this test's Needs built on test008's floor | test008 floor | bytes, boot ms, RAM, current |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test (test builds use the default flags: user, 2026-10-29) | the faster one stays | |

## Boot time

After a brown-out the BL616 cold-starts (HBN RAM lost): its boot to sleep, and any K230 boot it triggers.

## Battery energy

The charge left where sessions start to fail: the rest voltage there -> state of charge (ENERGY.txt section 1, usable
charge).
