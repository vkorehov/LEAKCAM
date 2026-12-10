---
name: leakcam-test-speed
description: Keep LEAKCAM test runs fast and their starting state right - the speed rules learned 2026-11-08 (UI Automator idle waits, live redraws, fixed sleeps, waits for events that cannot come, state a stopped test leaves behind) and the essential suite's start state. Use when writing or changing any tests/test1*/run.py, tools/test-runner helper or androidTest driver, and whenever a run shows pauses between steps or a step far slower than the app's own log.
---

# LEAKCAM test speed

User 2026-11-08: "huge pauses between cases ... could be sped up 3x", "apply similar speedup fixes to all tests",
"add rule and skill". Every rule below came from a measured pause.

## 1. Find the pause first

- Line the test's log up with the app's log (`adb logcat -v time -s LeakcamSetup:I`) and the board's console. A step
  that takes far longer in the driver than in the app (a board `found` 0.2 s after `scan on`, the driver's
  `ms_found` 17 s) is the driver waiting, not the product.
- Look at the gaps between consecutive log lines, not only at the test total.

## 2. Screen reading

- **Never `uiautomator dump`** on an app screen: it waits for 1 s of idle screen up to 10 s, and the setup screen's
  spinner never idles (10 s per dump). Use `phone.screen_xml()` (the test APK's `Screen` dump under `SelfRunner`:
  300 ms idle wait, the app keeps running). `uiautomator dump` stays only for system dialogs with no app animating
  (Play Protect in `phone.install()`).
- BleOp sets `Configurator.waitForIdleTimeout = 300` (UI Automator's own lookups wait for idle too).
- The app redraws a view only when its content changes, live values at most once a second (skill leakcam-app-ux 2d):
  a screen redrawn per BLE advertisement never idles.

## 3. Waiting

- **Poll the event, never a fixed sleep for it:** the board's `presence` (missed count, interval), `firmware()`,
  the server's state, the app's log line. A loop with a 0.3-1 s step and a bound of 2-3x the measured time.
- **No wait for what cannot happen:** an advert from a board on the full firmware (no BLE), a check-in while the
  server is stopped. Check the precondition first and skip.
- A negative check ("no scan starts on LEAKCAMs") waits one app period plus a margin (the bench's fast timing: 10 s /
  3), not a round 8-15 s.
- One app/instrumentation launch per step where possible: each `am instrument` costs ~2-3 s and BleOp's restarts the
  app.

## 4. State

- A test that changes the board's persistent state (a decoy network, the slot, intervals, the server's lists)
  restores it in `finally`. Stopping a run halfway skips that: test110's decoy network ("t110-decoy") stayed, the full
  firmware found no such SSID (check-in 0x10), lost presence and fell to the setup firmware over and over.
- The essential suite (`run_tests.py --essential`, tests/README.md) sets its start state before every test
  (`product_start()`): the full firmware with the bench's own network, else set over the cable (cable.py). A test
  never assumes "some network stored" means the right one.
- The phone left clean after EVERY test and every ad-hoc bench script (user 2026-11-12, twice): the leak cleared at
  the server, every alert acked, no LEAKCAM notification left (a `changed` check opens a leak and its alert, an upload
  pushes `media`). `phone.phone_clean()` does it and checks `dumpsys notification` (force-stops the app if one stays);
  harness `finish()` and tools/power-bringup/board.py's atexit (once the board was used) call it. Board work only
  through board.py, so a script that ends early still cleans.
- A deliberate crash left by a stopped test128 stops the next batch at its crash check: clear it (`crash clear`) and
  say so; it is not a product fault.

## 5. Shape of a run

- Hand steps (USB-C 1 out/in, bench <-> phone) go through the relay box (`phone.hand()` -> skill
  leakcam-bench-relays); only probe wet/dry still need a hand. The bench phone runs at minimum screen brightness.


- Regular runs are one pass; repeats and soaks only with `--stress` (test106's 8 setups, test126's 10 round trips).
- 1xx tests run on the product firmware and the real app only (no test images); hand tests are grouped and run
  together after everything automatic.

## Event waits, never fixed sleeps (user 2026-11-09: "audit all sleeps and waits now, no need to wait once we have automation")

| After | Wait for (helper) | Was |
|---|---|---|
| BL616 `reboot` / switch | `board.bl_back()`: port gone, then the shell answering | sleep 2-4 s + port poll + 2 s |
| relay plug / unplug | `phone.usb_seen(plugged)`: the board's own evlog USB edge | sleep 5 s |
| `systemctl start leakcam-server` | `phone.server_up()`: GET / answers | sleep 1 s |
| UI tap / screen change | test135 `dump_until(pred)`; BleOp `Until.gone(dialog)` | sleep 0.4-2 s |
| phone USB role swap | test113 `replug_roles()`: until `host_connected` false | sleep 3 s |
| a board's state (check failed, setup stays) | a state command (`switch_to_full`: running / failed / no check) | a wait for its console line: printed before the read, the wait sat 15 s every run |
| "nothing happens" checks | the next event that would show it (test135: the next presence refresh `mine <id>`) | sleep 4-8 s |

- Polls: 0.1-0.5 s on cheap reads (console, server, logcat); never 2-3 s.
- A console read always gets an `until` that also matches `not found` (a command the other firmware lacks waited its
  whole timeout: blecore 3 s, the power test commands 14.8 s per suite transition).
- Suite transition now ~5.5 s (the BL616 reboot's USB re-enumeration through VMware), the wedge check 0.1 s.
- The wedge check (phone.wedge()) stays everywhere (user: "keep it in general"): harness Run start + finish,
  run_tests before the batch and after every test; `--wedge-probe` adds a sleep probe per test.

## 6. No long waits, ever (user 2026-11-09: "fix stucked test already dont wait", "avoid long waits in general")

- **Every wait has a bound of 2-3x its measured time and FAILS at the bound with the reason.** Never a 120-900 s
  fallback. The bench is hands-free: nobody answers a hand step, so a fallback to hands is a stuck run.
  `phone.hand()` returns None at once when the relay box does not answer (after one retry); callers fail on None.
- **Retry a flaky link once, then fail:** the relay app's "write failed" (2026-11-09) cost 10 min until the run's
  timeout; one retry reconnects. The same for adb, BLE ops, server calls: one retry, never a long wait.
- **Wait for state, not a line:** a console line printed before the reader started is never seen (test128 step 5 sat
  15 s every run). Give the firmware a state command and poll it; the state also shows when there is nothing to wait
  for ("no check": skip).
- **Never wait for a periodic event: trigger it** (`presence now`, not the next 60 s check-in: test128 step 3,
  57 s -> 0.2 s).
- **A runner command always under `timeout`** with 2x the test's run time, its output to a file (not a pipe: a
  pipe hid a hang for 300 s), so a hang shows at once and the log tells where.
- **Watch every run:** a log line older than its step's bound is a hang: look now, do not wait for the runner.
- A heuristic built for hand plugging (test113's "wrong cable") does not apply to relay moves: with the box, the
  cable cannot be wrong; a slow console is only logged.

## 7. Battery steps with the full firmware's HBN sleep (2026-11-10)

- On battery the full firmware sleeps in HBN: its console is gone between wakes. `phone.hand("battery")` sends
  `hbn off` first (awake until the next reset) unless `phone.KEEP_AWAKE` is False (test141, the sleep's own test).
  A test that resets or switches the firmware on battery and then needs the console sends `hbn off` again.
- Shorten what the sleep waits for: the server's check-in interval (PUT intervals) and `climate quiet <s>` (kept
  through the sleeps); never wait out the product's 60 min / 10 min / 3 h.
- `r.set(key, ...)`: the key is a regex over the README's metric rows: a row name with parentheses never matches;
  use the harness's short keys (`temp`, `memory`, ...) or a plain prefix ("Memory BL616").

