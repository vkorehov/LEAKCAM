# test137: the K230 leak job: takes, sends, waits (product pair: the K230 program's job + its link frames)

Status: **planned (5.3.30), not run** (2026-11-17): rewritten for DESIGN.md 5.3.30 (the board compares nothing).
The board-side job (history files, imgdiff, verdicts `new / same / light / changed`) passed 12/12 on the real
cameras on 2026-11-12 and 2026-11-14; those runs and their figures are in HISTORY.md.

The leak check of the one K230 program (DESIGN.md 5.3.8, 5.3.30; firmware/k230_app/main/job.c): both cameras at the
full frame (2592x1944) with the slot's exposure and white balance, each picture's settings in its EXIF (DateTimeOriginal
UTC, ExposureTime, gain, white balance preset and gains, LEDs, slot), both uploaded to `POST /v1/devices/<id>/check`
through the BL616's bridge; the job **waits for the server's answer** and sends `DONE,<cam0>,<cam1>,<next s>,<checkin s>`
to the BL616 the moment it arrives (each camera `sent` / `failed`; `noserver` with -1,-1 when no answer comes). On USB
power (the bench) the K230 is on the whole time: each check is the BL616's `CHECK` (`leak check` on its console).
This test is the K230 side; the BL616's use of `DONE` (RTC wake, interval, HBN RAM, battery) is test153.

## Setup

Product BL616 pair + product K230 image built for 5.3.30 (no imgdiff, no history files, no kmodel), USB-C 1 on the
bench (USB power: the K230 on), the server on the PC with the check route and a test switch that fixes its answer
(`next` 15 / 300 / -1, or no answer) so the board side can be run without real water. No phone, no hand.

## Needs (build features and dependencies)

K230: job.c (capture both cameras, EXIF, the upload, the wait, `DONE` with the answer), jpeg.c / the VPU JPEG, the
bridge (bl616_nethub), the relay's CHECK/DONE. BL616 full: leak_check.c (`leak check`, DONE parsed with its four
fields, metrics_job). Server: `POST /v1/devices/<id>/check` (tests/test152), the answer's `next` / `checkin`.

## Steps

1. **A check, plain:** `leak check` -> both pictures kept by the server (2592x1944 JPEG each), EXIF
   with every field above (the slot = the nearest slot start), `DONE,sent,sent,n=<next>,c=<checkin>` with the server's
   values; the BL616 logs it.
2. **Nothing compared or kept on the board:** after 5 checks /sdcard/leakcam holds no `cam<N>*.hist`, no `ignore`, no
   `focus_ref`; no `imgdiff` / `change` lines on the K230 console; the program's image has no kmodel.
3. **The answer at once:** the time from the server's answer (the K230's `job: answer` line) to `DONE` on the BL616
   (`leak: DONE ...`) under 50 ms; the K230 sends nothing before the answer.
4. **A follow-up within a minute** (server answers `next` 15): the K230 stays on, takes and uploads again 15 s later
   (+-1 s), no `DONE` in between; `DONE` after the last one (the server answers -1 then).
5. **No server** (the server stopped): the K230 waits its 20 s answer timeout, then `DONE,noserver,noserver,n=-1,c=-1`;
   nothing kept on the board for later (no store-and-forward).
6. **One camera fails** (cam1's sensor not opened: a test token to be added to job.c): `DONE,sent,failed,n=<next>,c=<checkin>`, the
   other camera's picture at the server.
7. **Ignored at the server is still sent:** camera 0 ignored in the app: the check still uploads both
   (`DONE,sent,sent,...`); the server skips camera 0 (test152).
8. **Repeated checks, memory:** 8 checks in a row: the K230 program's heap and the BL616's free heap do not grow; no
   TCP connection left on the BL616 (lwip lines) after each.
9. **Speed:** per check: capture (both cameras, LEDs on until the exposure is steady), JPEG, upload, server answer,
   DONE: each step's time from the K230 console and the BL616 log.

## Pass

Both pictures at the server with full EXIF on every check, `DONE` with the server's `next` / `checkin` within 50 ms of
the answer, follow-ups within a minute without a new `DONE` in between, `noserver` / `failed` as above, nothing compared
or kept on the board, no memory growth over 8 checks.

## Result

Not run under 5.3.30. Earlier (board-side comparison, 2026-11-07 .. 2026-11-14): HISTORY.md.

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, reset release -> app init | n/a: the K230 runs already (USB power); its boot is test045/test113's | test022 | |
| This part's boot share | **MISSING**: the job thread's start to its first upload | - | |
| Test run time | **MISSING** | - | |
| Check: CHECK -> DONE | **MISSING** (capture + JPEG + upload + answer) | the answer within 5 s of the upload's end (DESIGN.md 5.3.30) | BL616 log |
| Job steps: capture / JPEG / upload / answer / DONE | **MISSING** | photo path: both cameras 0.60-0.66 s, 2 JPEGs +0.6 s (test143) | K230 console steps |
| Speed / rate against the top | **MISSING**: upload Mbit/s against the bridge's 27.5 (test100) | SPEEDS.txt | |
| Current idle / during | n/a: on USB power, not metered (test102) | floor (test031) | |
| Voltage under load (min) | n/a: on USB power | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: on USB power; test102 / test153 | - | |
| Per day | n/a: test104 | ENERGY.txt line | |
| Temperature die / board (start / peak / end) | **MISSING** | K230 limit (datasheet) | |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** (8 checks) | no leak | |
| Image (sizes) | **MISSING**: /app/leakcam without imgdiff / change.cc | minimal image (rule) | |
| Compile flags | **MISSING** | smallest code (rule) | |
| Features over the minimal image | job.c upload + wait (K230), leak_check.c DONE fields (BL616) | test008 floor | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

n/a on USB (the K230 is on); the boot inside a battery check is test153 / test101.

## Battery energy

n/a on USB; a check's energy with its upload is test102 / test153.
