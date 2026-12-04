# bug-009: on battery the sleeping setup firmware is not received by the phone (it believes it advertises)

**RESOLVED 2026-11-20 06:32 UTC: the bench phone's Bluetooth stack, not the board.** After `cmd bluetooth_manager disable` + `enable` on the phone the board on battery was found in 5.3 s, and test106 --battery passed (found after 6 s, set up, back in the full firmware with the network). Fix (bench): tools/test-runner/phone.py session_start() restarts the phone's Bluetooth once per session. The board's firmware is unchanged.

Found: 2026-11-19 21:16 UTC, tests/test106 --battery, test117 --battery, test129 --battery (essential suite). Status:
**resolved (the bench phone's Bluetooth; restart per session), was priority** (user 2026-11-20: "document bug please in details and solve it as a priority"). Last pass of the
battery setups: 2026-11-14 (test106 --battery 5/5).

## Why it matters

A board on its cell (USB-C 1 out) that needs a setup (new, network lost, no user left) is in the setup firmware, asleep
between 2 s advertising events (DESIGN.md 5.3.1, skill bl616-ble-low-power). If the phone never receives those adverts,
nobody can set the board up without a cable: the battery setup, the "network gone" recovery (test117) and the app's
battery row (test129) all fail.

## What happens

- USB-C 1 out (relay K4), `switch_to_setup lost` on the full firmware's console: `slot: 0 -> 1, reset in 0.5 s`, the
  setup firmware starts on the cell.
- The phone's scans (LEAKCAM app, 3 x 20 s, and the tests' 60-195 s): **nothing found at all**, not this board, not any
  LEAKCAM (`{'found': False}`).
- USB-C 1 back in: the setup firmware's evlog for that window:
  `usb unplugged` -> `adv on, 2000 ms` -> `sleep begins` (PDS_CTL 14006b00, BLE_0x100 0000ee2c) -> ... -> `usb plugged`
  -> `sleep ends, 42 advertising wakes`: by its own account the controller woke the app for advertising events the
  whole time (42 in the window).
- The same image on USB (awake, no sleep): found by the phone in 5 s, name 7C3E8262B149.
- No crash record; the setup firmware's wedge detector (setup_sleep.c: no advertising wake in 30 s asleep) logged no
  WEDGE; the BLE core's clock ticks afterwards (blecore BLE_0x100 05a6a30d -> 05a6ca21 -> 05a6efdb).
- Board state collected: board-state-2026-11-20.txt (version, crash, blecore, evlog).

## Ruled out

- **Tonight's code** (the crash record's 72-character message, the 768-byte upload form, k230_session.c): the setup
  firmware built with the old 512-byte form fails the same; built from the 2026-11-14 commit's bl616_common (28466a3,
  every file changed since restored to it) fails the same.
- **A BLE core wedge** (bug-006, memory ble-core-wedge): the runner's check said "wedged" once (22:07 UTC, blecore read
  0 for 2 s right after a replug); a false alarm: the core ticks, no WEDGE in the evlog. The check gives false alarms
  right after a plug or wake.
- **The phone's scan in general:** it finds the board on USB in 5 s in the same session.

## Not yet known (the leads)

1. What goes over the air while asleep: are the adverts sent at all (TX), with what interval, address, payload? The
   phone's raw scan (nRF Connect on the bench phone, or the app's scan without its filter) during a battery window.
2. What the app filters on (service UUID / name / manufacturer data): the sleeping firmware may advertise a different
   payload (e.g. its battery or "creds" flags) or a non-connectable / different address type that the filter drops.
3. What changed since 2026-11-14 beyond bl616_common: the setup firmware's own sources (bl616_setup), the SDK, the app,
   the phone (Android update?), the board (cell level, antenna).
4. bug-007's pattern (the host says it advertises, nothing on air after a connection in the sleep): whether a phone
   connection preceded tonight's first failed window (test106's USB setups at 21:05, then --battery at 21:16 UTC).

## Reproduce (no hands, about 2 min)

USB-C 1 out (`phone.hand('unplug USB-C 1','unplugged')`), `bl('switch_to_setup lost')`, `phone.seen(dev, 90)` -> None;
USB-C 1 in, `bl('evlog')`: the window's "advertising wakes".

## Cause (found 2026-11-20 06:27 UTC)

The board advertised the whole time (its evlog: 42 advertising wakes in one sleep window). The phone's Bluetooth stack had
degraded overnight: on USB, where the board advertises every 100-150 ms, a scan took 5.1 s to find it (normally under
a second); the 2 s battery adverts were not delivered at all. One Bluetooth off/on on the phone: found on battery in
5.3 s. Why the stack degraded is not known (a night of scans, connections and the relay app's standing connection to
the relay box); the session restart keeps every test run from inheriting it.

Lesson: the receiving side is the first suspect when the board's own log says it sent; a phone scan of a USB board
slower than ~1 s is the sign.
