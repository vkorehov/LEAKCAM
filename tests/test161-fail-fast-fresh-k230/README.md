# test161: a failed grab or allocation ends the K230's program, the leak check runs again on a fresh K230 (whole product flow, product firmware)

Status: **written, not run yet: the K230 and BL616 images with the change are to be built and flashed** (2026-11-19).

User 2026-11-19: "lets just exit program", "record as decided", "add test case for this edge case", "always fail
fast on any failed allocation", "allocation should exit, we cannot do much and staying will be worse", "fatal
errors leave crash recorder record". DESIGN.md 5.3.3 (DECIDED): no camera reopen inside one program run (test160:
each reopen lost ~4.3 KB of the kernel heap); every failed allocation is fatal (alloc.c); a leak check under way is
asked again once on a fresh K230.

## Setup

Product BL616 pair + product K230 image, full firmware, USB power, the server's answer mocked (check_answer).

## Needs (build features and dependencies)

K230: alloc.c (the allocation wraps, -Wl,--wrap in rtsmart/Makefile), job.c (grab_open's FATAL, the tokens
`grabfail` and `nomem`), leakcam.c (fatal). BL616: leak_check.c (the retry after a FATAL), k230_session.c
(crash_rec_k230, k230_session_fatal). Runner: run.py.

## Steps

For each token (`grabfail`, then `nomem`): the sim file reset and the one-shot markers removed, the token echoed into
/sdcard/leakcam/sim, `leak check` on the BL616; wait for the crash record with the FATAL line, then for the check's
DONE; `crash clear`. At the end the sim file reset again and the answer mock removed.

## Pass

Each case: the BL616's crash record holds the program's FATAL line; the check's DONE comes with both pictures sent
within 60 s of the ask; the check counted once (checks +1).

## Result

Not run yet.

Open: run it once both images are flashed.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: not a boot test | target (test022) | |
| This part's boot share | n/a | - | |
| Test run time | 216 s automated (run.py, 2026-11-19), no setup | - | |
| Ask -> DONE after a FATAL | **MISSING** | under 60 s | the fresh K230's boot + the check |
| Speed / rate against the top | n/a: not a link test | SPEEDS.txt | |
| Current idle / during (min / avg / peak) | n/a: on USB | floor (test031) | |
| Voltage under load (min) | n/a: on USB | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: on USB | - | |
| Per day | n/a | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not a thermal test | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** | no leak | the fresh K230: its kernel heap anew |
| Image (sizes) | BL616 test firmware 1426720 B (2026-11-19, on the board at the run) | minimal image (rule) | alloc.c's wraps |
| Compile flags | as test153 | smallest code (rule) | |
| Features over the minimal image | the tokens `grabfail`, `nomem` (test only, a few lines) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a: not a boot test.

## Battery energy

n/a: on USB.
