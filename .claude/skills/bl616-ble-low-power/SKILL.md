---
name: bl616-ble-low-power
description: Build and change the LEAKCAM BL616 setup firmware - BLE low-energy advertising while the chip sleeps in PDS (bouffalo_sdk CONFIG_LPAPP, lpfw, tickless_accurate, examples/pmu/wl_ble_lp) with the product's BLE provisioning (ble_pairing.c, wifi_check.c on wifi_setup.c) - the build options, the bring-up order, the hard rules learned on rev 1 (the BLE core wedge, clock gating, include order, USB across sleep, watchdog wakes), how to measure, and the step-by-step path. Use before touching tests/firmware/bl616_setup_test, firmware/bl616_setup/wifi_setup.c, ble_pairing_sleep_ok(), any CONFIG_LPAPP / tickless build, or when a low-power BLE test hangs, never sleeps, or BLE does not start.
---

# BL616 BLE low-power setup firmware (LEAKCAM rev 1)

Reference: tests/test120, test121 (2026-11-01). Code: the setup firmware `firmware/bl616_setup` (main.c,
`setup_boot.c` the start, `setup_sleep.c` the PDS sleep / BLE-idle veto / USB plug wake, `wifi_setup.c` the wifi_link.h
interface without the NetHub bridge, its defconfig: only what setup mode needs, user 2026-11-01); its test bed
`tests/firmware/bl616_setup_test` (the same sources and defconfig, test commands instead of main.c); shared modules in
`firmware/bl616_common` (`ble_pairing.c`, `wdg_guard.c` with `wdg_guard_feed_hold()`). Design: DESIGN.md 5.3.1 (setup mode,
two firmwares in the two flash slots).

## 0. Two projects, one setup firmware (user rule, 2026-11-26)

The cat feeder's setup firmware (`~/cat-feeder/firmware/bl616_setup`, `bl616_common`) is a copy of LEAKCAM's
(`~/k230d-hw/LEAKCAM/firmware/bl616_setup`, `bl616_common`). **Every fix, rename or change to setup-firmware code is
made in both projects in the same piece of work, and both are built** ("setup firmware always fix in two projects").
That includes `wifi_check*`, BLE pairing, provisioning, the PDS sleep, the check-in and switch, and the matching
constants in each phone app. Where the counterpart lives elsewhere, change it there (the feeder's setup `ota.c` =
LEAKCAM's `bl616_full/ota_fetch.c`). Names since 2026-11-26: `WIFI_CHK_*` / `wifi_chk_*` (was `WCHK_*`), `flash_chunk()`
(was `sink()`).

## 1. One feature at a time (user rule, 2026-11-01)

Start from the last build that worked on the board and add one thing per build; flash and test it before the next.
When something breaks, go back to working code first, never stack fixes on a broken build. The order that worked:

1. The SDK example's own start (Wi-Fi task + BLE task from `lp_boot`), `ble_start_adv`, a sleep window.
2. + the product modules linked but not called (ble_pairing.c, wifi_check.c, wifi_setup.c, pt_ble.c) and
   `CONFIG_BT_FIXED_PASSKEY=y` (ble_pairing.c needs `bt_passkey_set`: the two cannot be split).
3. + `ble_pairing_start()` in place of the example's BLE start; phone scan while awake.
4. + the BLE-idle veto in the idle hook (section 3); case D (section 5) passes.
5. Phone discovery during a sleep window; then the connection wake, the USB plug wake, the full setup.

A build-option change (defconfig, CMakeLists) is a full SDK rebuild (~20 min): run it in the background. A code-only
change is ~1 min. Chain build and flash: `if make; then make flash; fi` - a `make; make flash` flashed the old image
after a failed build once.

## 2. Build

- `CONFIG_LPAPP=y` (lpfw appended to the image), `CONFIG_TICKLESS_EXT=y` + `CONFIG_TICKLESS_ACCURATE=y` (the example
  sets only ACCURATE: tickless_enter undefined), controller library `ble1m0s1bredr0`, `CONFIG_BSP_USB=y`.
- **The test folder first on the include path** (`sdk_add_include_directories(.)` before the product folder): both
  have FreeRTOSConfig.h and lwipopts_user.h; with the product's first the kernel had no tickless idle and never called
  the sleep hook (61 mA, zero sleeps). Any test firmware sharing the product folder: check which same-named header
  wins.
- RAM: lpfw_share takes 30 KB of ram_wifi; it does not fit next to NetHub (bl616_powertest + LPAPP over by 30144
  bytes). Hence setup and operational are two firmwares (DESIGN.md 5.3.1).
- `SHELL_CMD_EXPORT_ALIAS` help texts: no apostrophe (the macro breaks: "unterminated argument list").

## 3. Hard rules

- **Never enter the SDK's sleep path while BLE is up but idle** (started, not advertising, not connected). The
  accurate tickless calls `btble_controller_sleep(0)` for the controller's next deadline before any veto
  (pm_sleep_check runs later); with no deadline the BLE core goes to sleep for good, the BL616 path never restores it,
  and after any software reset `btble_controller_init` spins forever in `rwip_init -> rwip_rand_init ->
  rwip_time_get` (bit 31 of 0x28000100 never clears; the core's registers read 0). Not cleared by reboot, the ROM/ISP
  path, the watchdog, GLB_SW_POR/System reset, the BTDM/BLE2 resets, DEEPSLCNTL SOFT_WAKEUP_REQ or PDS register
  writes: only the EN pin. The setup firmware's `__wrap_vApplicationSleep` idles with `__WFI()` while
  `ble_pairing_sleep_ok()` is false. A pm_sleep_check veto is too late. Setup mode always advertises anyway.
- **The controller's PDS reset stays off** (`btblecontroller_software_pds_reset` empty, ble_pairing.c): the SDK's
  reset drops the USB PHY for good. BLE sleep works without it (test120).
- **Clocks:** with CONFIG_LPAPP the board init (`peripheral_clock_init_lp`) gates nearly everything: USB only with
  `CONFIG_BSP_USB`, the watchdog's clock never (`wdg_guard_start()` enables it), and both must be re-enabled after
  each wake. **The SDK's `board_recovery()` in `lp_exit()` runs `peripheral_clock_init_lp()` again, which rewrites the
  gates: anything ungated before it is gated again.** Ungate after it (the watchdog: `wdg_guard_pause(false)`). `GLB_PER_Clock_UnGate()` ignores the BLE clocks on the BL616 (its one BLE gate is CGEN_S3_BT_BLE2,
  bit 10); the BLE start does not need it.
- **USB across the sleep:** the console is detached once for the whole sleep window (`usb_console_suspend()` in
  `lp_enter`), not around every advertising wake, and comes back at the window's end or on a phone connection.
- **Watchdog:** its feed task (1 s) woke the chip twice per 2 s advertising interval (180 wakes in 120 s);
  `wdg_guard_feed_hold(true)` for the window. `wdg_guard_pause()` around each sleep restarts the counter, so an app
  hung while awake is still reset.
- **The watchdog after a PDS wake needs its clock AND its whole setup again** (tests/test124, 2026-11-02): with the
  gate lost it reads enabled but stands still (a hang after any sleep was never reset, only EN ended it); with the gate
  back but the setup lost (PDS drops the timer's clock source and divider) it counts fast and resets a few seconds into
  every window. `wdg_guard_pause(false)`: ungate, `bflb_wdg_init()`, reset, start. Prove any wake-path change with
  `lp_wdg` after a window (counter at 1 kHz) and one `crash hang` after a window: it must reset by itself.
- **The example's lp_exit turned the sleep off on every BLE wake:** on the BL616 every advertising event wakes the
  app; only a connection or the window's end turns it off.
- **Clock source:** the example stores the passive crystal and resets; `app_set_clock_source(CLOCK_SOURCE_RC)`
  instead (Y3 needs the HBN pulls off and a start-up wait, test032).
- **Steps after the scheduler, on command** (`lp_boot`): the USB console is up first, so a hang in a step still lets
  `make flash` work, and VMware attaches a device only ~4 s after it appears.
- **The crash recorder does not see one stuck task** while the rest runs (the watchdog stays fed). To add: a deadline
  per start step (assert after N s) with the stuck task's saved PC and stack. Meanwhile `lp_task <name>` dumps a
  task's saved context (PC and return addresses for addr2line in the build container).

## 4. Measuring

- `lp_boot`, then BLE starts by itself (product advertisement every 2 s); `wakeup_timer <ms> 0` opens a sleep window;
  `lp_sleepstat` (hook calls, max idle, sleeps entered, BLE-idle vetoes), `lp_pwr` (the window's PDS / app time and the
  SDK's predicted current, kept for after the window; printed at its end it was lost before USB came back).
- 2 s advertising (2026-11-01): 99.4 % in PDS, ~12 ms awake per advertisement, SDK prediction ~420-434 uA; USB-C 1
  reads 1290-1300 uA, which is the charger's floor (1.23 mA asleep through USB, test031), not the battery current.
  Battery side: on the next assembled board; meanwhile the vendor's 428 uA. Pure PDS through USB: 1300 uA too.
- Phone discovery in a sleep window (BleOp `scan`, 10 tries 7 s apart): 10/10, median 1.14 s, max 3.7 s.
- Read the device ID and PIN before a window (the USB serial is gone while it sleeps).

## 4a. USB plug wake (tests/test121, pass 2/2)

- `bl_lp_io_wakeup_cfg` with only IO3 (PGOOD, low = USB power) unmasked, falling edge, no pulls in sleep (the SDK's
  `io_test` pulls every group: wrong for this board). The callback runs in a software interrupt: notify a task.
- With USB present the setup firmware does not sleep. A network stored: the full firmware takes over (slot switch,
  firmware/bl616_common/slot.c, tests/test126); none stored: it stays, awake, advertising (BLE is needed).

## 4b. All setup in the setup firmware, the normal run in the full one (user, 2026-11-02)

The full firmware has no BLE: no network, presence lost, or a phone's "ble":1 through the server -> `slot_switch()`
into the setup firmware. Never add BLE back to bl616_full; its old provision.c / ble_pairing.c use goes once the
switch runs on the board. The USB cable setup (tests/test113) is the setup firmware's too: it powers the K230 with a
relay image (USB0 CDC -> link UART) only while the phone is plugged in, no session.

## 5. The wedge cases (reproduce before claiming a fix)

A: no sleep, reboot - BLE up. B: advertising window, reboot - up. C: advertising off, no sleep, reboot - up.
D: advertising off, sleep window, reboot - **wedged without the veto**, up with it (20:01 UTC). Each wedge costs an
EN tap or a power loss (cell out + USB off ~10 s) (PR1 pad 5 to pad 3); the chip may then start in the ROM: `bl616_isp.py --boot <the 349b port>`.
E: a PDS sleep before BLE runs - **wedged** (bugs/bug-006, 2026-11-03): on battery the start began the sleep while
`ble_start` was still in app_clock_init(), and the veto's old "not started yet -> sleep ok" let it through; every
battery start of the setup firmware wedged. Reproduce on USB without hands on the test bed: a reset, `lp_boot` and at
once `wakeup_timer 5000 usb` -> `ble_start` spinning, `lp_sleepstat` "sleeps entered 1, BLE idle vetoes 0".
Rule: `ble_pairing_sleep_ok()` = the host's BT_DEV_ADVERTISING flag (or `never`: no PIN, BLE never started -
sleeps fine, bug-006 case nopin); never a sleep path before BLE advertises.
F: the slot switch's POR reset inside a sleep window on USB (2 s advertising, `lp_reset_in`): up 3/3; on battery a
setup run that slept and switched DID leave the core wedged for the next start (bug-006, 2026-11-03). Rule: the setup
firmware resets the PDS block first thing in main(), before board_init() (USB up after it: fine; at BLE start it
killed USB) - any reset (switch, watchdog, brown-out) then starts on a clean core.
G: a phone connection ending inside a sleep window (bugs/bug-007, 2026-11-04): with the sleep back at once after the
advertising restart, the controller answered "no deadline" and stayed parked - never advertised again though the
host said it did (1 session of 6, the phone-gone case not found in 60 s). Refusing the sleep while it answers 0 (a
btble_controller_sleep wrap) made it worse: asked at every idle it never got going, the watchdog reset the chip.
Rule: awake during a connection, the sleep back 1 s after the phone left (setup_sleep.c on_link); run
`bugs/bug-006/cases.py` (gone, connects, nopin; no hands) after any change to the sleep or BLE code.
Every start path that differs between USB and battery (sleep begun or not) must be run on battery, or as its USB
stand-in (`wakeup_timer ... usb`), before a pass: tests 106/117/119 all ran on USB and never began a sleep.
H: the parked controller (2026-11-08/09): the setup firmware asleep on the cell, the host advertising, but the
controller never woke the chip (LPFW active 0 ms, one PDS sleep per window): no phone found the board on any firmware
(the 11-03 build that passed test116 too) until a power loss (cell out + USB off). Trigger not found yet: 3 plain
unplug/sleep/plug cycles and 3 with a phone session in the window did not reproduce it.

## 6. Wedge detector in the product (2026-11-09)

- `setup_sleep.c`: lp_exit counts LPFW_WAKEUP_BLE wakes; a 30 s timer while asleep logs `WEDGE BLE parked` when
  advertising per the host and no BLE wake came (once per window); `sleep ends` carries the window's BLE wakes
  (healthy: 15-25 in ~35 s at 2 s). `setup_boot.c`: BLE start not done in 5 s -> `WEDGE BLE start stuck`.
- `blecore.c`: register dumps into the evlog (EV_REG, 32-bit values, evlog "EVL3", 48 entries) at boot (PDS only,
  before main's PDS reset), sleep begin/end, each detection; `blecore` prints them live.
- What the registers mean (measured): PDS_CTL/CTL4/CTL5 3459fbf0/03303003/00000300 in EVERY healthy sleep and boot
  after firmware ran: not a wedge sign (test120's "wedged" pattern was just that). 0x28000100 reads 0 right after a
  wake on a healthy core; awake on USB it is a live value (0000f255...). Wedge sign: 0 or bit 31 stuck while awake.
- Test precondition: `phone.ready()` -> `phone.wedge()` fails a run on a WEDGE in the evlog or a dead core.

## The phone hears ~40 % of the adverts while it is on 2.4 GHz Wi-Fi (cat-feeder test100, 2026-12-03)

Not a board fault. Measured with the test driver's `listen` op (every advert's time + RSSI for 20 s, board awake at
100 ms): bench phone on 2.4 GHz Wi-Fi 76-91 of ~190 heard, gaps up to 1.6 s; the same with its Wi-Fi off 151 heard,
longest gap 0.44 s. The phone's radio shares its time between Wi-Fi and the BLE scan (LOW_LATENCY scan mode does not
help); the relay box's BLE connection makes no difference. The bench phone has been on 2.4 GHz only since 2026-11-11
(LEAKCAM found 10/10, median 1.14 s on 2026-11-01 on 5 GHz; "8-9 of 10" and "not seen on battery" came after).

- Design for 40 %: P(miss in a scan) = 0.6 ^ (scan time / advertising interval). Asleep at 2 s: a 10 s scan misses
  8 %, a 6 s scan 22 %; at 1 s: 0.6 % and 4.7 %. Never a "10 of 10 within 3 adverts" criterion.
- "The scan misses the sleeping board": before touching PDS / lpfw, run `listen` awake and asleep and with the
  phone's Wi-Fi off. Wi-Fi off needs a script ON the phone (adb is over Wi-Fi): `adb shell "(svc wifi disable; sleep 4;
  am instrument ... > /data/local/tmp/out.txt; svc wifi enable)"` started with subprocess.Popen and not waited for
  (with `&` inside `adb shell` the call stays open and phone.adb() runs it twice), then `phone.adb_up()` (the port
  moves) and read the file. One Wi-Fi-off run exists so far (2026-12-03); the repeat on 12-04 lost the phone from
  the network before any result (cat-feeder test100 HISTORY).
- Gaps between heard adverts that are whole multiples of the interval = adverts lost at the receiver in bursts.
