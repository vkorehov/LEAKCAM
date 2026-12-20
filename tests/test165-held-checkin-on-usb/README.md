# test165: on USB power the board hears from the server within seconds (whole product flow, product firmware)

Status: **steps 1, 2 and 4 pass by hand over Wi-Fi, the runner not run** (2026-12-20, the board on USB power with no
data cable, bench server on the PC): an interval change at the server was on the board 2.0 s and 2.1 s later, a
"Take video" was handed to the board 2 s after the request. Open: `run.py` as a whole (it reads the console, so it
needs the data cable) and with it step 3, the leak check started in the middle of a hold.

DESIGN.md 5.3.12 "Commands at once on USB power: the held check-in". User 2026-12-20: "on USB power ... always
using streaming commands from HTTP from server", "it doesnt make sense to poll 1 minute", "on USB i want to have it
long polling instead of 1 min poll". On USB power the BL616 sends its check-in with `?wait=<s>`; the server holds the
answer until it has something for the board or the wait is over (50 s), and the board checks in again 1 s after the
answer. While it waits, the board gives the radio up at once for a leak check or a capture.

## Setup

The bench board on USB power, the full firmware, the bench server on the PC. No hands.

## Needs (build features and dependencies)

- BL616 full firmware: presence.c (the held check-in), wifi_check.c (`waiting`), tls_link.c (`tls_link_hold`),
  leak_check.c, capture.c, usb_power.c.
- Server: stream.go (the hold), main.go (`poll`).
- Host: tools/test-runner harness.py, board.py, phone.py.

## Steps

1. The interval set to 60 s, one check-in asked, so the board is told and its next check-ins are held.
2. Three times: the check-in interval changed at the server by PUT (61, 62, 60 s), with no check-in asked on the
   board; the time until the board's `presence` shows it.
3. A leak check asked on the console in the middle of a hold; its `DONE`.
4. One more change at the server; the time until the board has it.

## Pass

- Every change is on the board within 10 s (the interval is 60 s: without the hold it takes up to 60 s).
- The leak check started during a hold uploads both pictures (`sent,sent`).
- After the leak check a change is again on the board within 10 s.
- No check-in failed during the run (`fails` unchanged).

## Result

- A change at the server reaches the board in about 2 s on USB power (2.0 s, 2.1 s; seen in the server's device
  state, `intervals` reported back by the board's next check-in), against up to 60 s without the hold.
- A capture asked at the server is handed over 2 s after the request.
- Held check-ins seen back to back (answer after 50 s, the next one 1 s later) with no failed check-in.

Open: step 3 and the runner (they need the console on the data cable).

## Metrics (skill leakcam-test-metrics)

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median / max of 5) | n/a: not measured in this run (the K230 stays on, USB power) | - | |
| This part's boot share | n/a: not measured (USB power, no meter) | - | |
| Test run time | **MISSING** | - | |
| Speed / rate against the top | a change on the board 2.0 s / 2.1 s after the PUT; a capture handed over after 2 s | a change on the board within 10 s | by hand over Wi-Fi |
| Current idle / during (min / avg / peak) | n/a: not measured (USB power, no meter) | floor (test031) | |
| Voltage under load (min) | n/a: not measured (USB power, no meter) | cell protection ~2.4 V (bug-004) | |
| Power, energy per operation | n/a: not measured (USB power, no meter) | - | |
| Per day | n/a: not measured (USB power, no meter) | ENERGY.txt | |
| Temperature die / board (start / peak / end) | n/a: not measured (USB power, no meter) | K230 limit | |
| Memory BL616 / K230 (start / min / end), leak | **MISSING** | no leak | |
| Image (sizes) | **MISSING** | minimal image (rule) | |
| Compile flags | the product's (-O3 -flto -march=rv64imafdcv) | smallest code (rule) | |
| Features over the minimal image | photonet.cc, the nncase runtime, photonet.kmodel | - | |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test | the faster one stays | |

## Boot time

Not measured: the K230 stays on (USB power).

## Battery energy

Not measured (USB power, no meter).
