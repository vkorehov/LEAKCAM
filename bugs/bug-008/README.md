# bug-008: the first K230 start after a NAND flash fails (no SPL, no heartbeat)

Found: 2026-11-19, tests/test157 (the first leak check after every `flash_nand.sh` failed). Status: fixed in the
BL616 firmware (bl616_common/k230_power.c, both firmwares); hardware cause = the bug-002 family, removed in rev 2
(v2.txt item 5, D5).

## What happened

Every first K230 session after a NAND flash: the BL616's `usb_full` powered the K230 (`USB power: K230 on`), and
the K230 showed nothing: no U-Boot SPL line, no USB device, no heartbeat. 20 s later the session ended `no heartbeat:
the program did not start` (a crash record sent to the server). The next power-on, 30 s later, booted normally
(first heartbeat 788 ms). `console-before-fix.log` (both consoles, 2026-11-19 06:49 UTC).

## Cause

`flash_nand.sh` ends with `k230 off` while the K230 sits in its ROM's USB boot, its D+ pulled up. The USB-C 1 ESD
array D5 takes its VCC from VUSB and feeds the K230's rails back from the host's D+ (bug-002): **the 3V3 fall took
14.3-14.5 ms** instead of 14-30 us (measured by the BL616's sense lines, three flashes). `usb_full`'s rule "USB
power: K230 on" then powered it again after the normal 300 ms settle: the K230 got no clean power-on reset and
stayed dead. A normal off (fast fall) followed by a power-on always booted.

Measured, not guessed: the `wait N s` experiments before it were invalid (usb_full re-powered the K230 at once, so
the wait never applied, test157 HISTORY); the two-console recording put the dead session right after the slow-fall off.

## Fix (firmware)

`k230_power.c`: a 3V3 fall slower than 1 ms (`FED_FALL_US`) or one that never ends arms a settle: **no power-on
within 2 s (`FED_SETTLE_MS`) of that off, whoever asks** (`k230_power_on` waits out the rest). Two races met on the
way, both in the same file:

1. The wait first sat in the off itself, with `rails_on` already false: usb_full's watch saw "off" and started a
   session (= a power-on) in the middle of the wait (06:56 UTC, 10 x "USB power: K230 on"). -> the wait moved into
   `k230_power_on`.
2. `rails_on` was cleared at the start of the off: a power-on from the watch task ran while the off was still in its
   300 ms, and the off's `k230_power_init()` then parked the power-on's sense pins: "3V3 did not come up", a false
   crash record (06:58 UTC, `console-first-fix-race.log`). -> `rails_on` cleared only at the off's end; the settle
   flag is only set by a slow off, never cleared by the session's second (fast) off.
3. With `rails_on` cleared at the off's end, a running session noticed `k230 off` late and its own off() (a second
   power-off) landed after the next `k230 usbboot`: the USB boot was cut, flash_nand.sh "no ROM in 15 s" (08:35 UTC).
   -> `k230 off` with a session running asks the session to end itself and waits (one owner of the power-off); only
   without a session does it cut the power directly. k230_usb_boot.py waits for the off's line (6 s).

## Result

2026-11-19 07:04 UTC, final firmware: BL616 pair flashed, then `flash_nand.sh`: off with 3V3 fall 14433 us, the
NAND image's USB device (1209:abd1) up 6 s later; one session start in `evlog`, `crash: no record`. Rule for the
product build: skill leakcam-product-build (power sequencing).

## Rev 2

D5 without a VCC pin tied to VUSB (v2.txt item 5) removes the back-feed; the settle stays as a guard.
