# test106: Wi-Fi setup from the phone, end to end

Status: **pass on the product pair** (2026-11-02 21:16-21:22 UTC: full firmware in slot 0, setup firmware in slot 1, all
BLE in the setup firmware; phone on adb over Wi-Fi): run.py 29/29, first setup 8.5 s from opening the app to Done,
8 repeats 8.4-9.5 s, every stored network back in the full firmware 3.1-4.1 s, no pairing dialog, crash record none.
Faster than the day's first product-pair runs (10.3-23.5 s): DHCP without the ARP check in the setup firmware too,
advertising every 100 ms while awake, the app bonding with every connect (HISTORY.md). The run's leak FAIL was false
(each setup ends in a reset); fixed in run.py. Earlier status (test firmware, product v1) below.

Status: **pass, steps 1 3 4 5 6 7 8** (2026-10-30, run.py 18/18; step 7 2026-10-31, hand_step7.py 5/5): setup 7.3-8.0 s
from opening the app to Done; on battery the app lists no board and a stored bond cannot connect; step 2 open (the test
firmware's battery wake to the stored network and a K230 session). **Product v1** (firmware/bl616, now firmware/bl616_full; 2026-11-01 09:33):
run.py 17/17 in 215 s, first setup 7.5 s, repeats 6.9-7.6 s, no leak, crash record none; with STATUS reconciliation
(attempt id, the app reads STATUS and reconnects after a lost link: test110), fail fast and checked return values.
With use case 2 (presence, the app's LEAKCAM list; 10:14): 17/17, repeats 9.4-10.5 s - the product's part (Send ->
Done) unchanged at 3.5 s, the rest the driver re-finding fields the presence refresh redrew (HISTORY.md).

Re-proved 2026-11-02 (above; DESIGN.md 5.3.1): the check's end goal is the API reachable: join -> address -> internet
-> a check-in answered by the presence server; STATUS gains "API not reachable"; and it runs on the setup firmware
(all setup there, the full firmware has no BLE). The pass above is on the earlier check (internet as the last step).

The installation flow as a user meets it: a new LEAKCAM on USB power, the LEAKCAM Setup app (android/, APP.txt) finds
it, pairs, sends the Wi-Fi network, the board checks and stores it in the BL616's flash; then, on battery, the
product's wakes use it (BL616 server check, K230 session over SDIO Wi-Fi). The BL616 side alone, characteristic by
characteristic, is test040.

## Setup

- BL616 test firmware (bl616_powertest, BLE provisioning and the Wi-Fi check from firmware/bl616_common); K230 test image
  (test019) for the session step.
- Android phone with the LEAKCAM Setup app (debug APK, `./gradlew assembleDebug`), on adb (USB to the VM or Wi-Fi
  adb); the app's steps driven by `adb shell uiautomator` / UI Automator so the run needs no hands, the system
  pairing dialog included. One run by hand on a second phone (another Android version) for the dialogs.
- Networks: the test network from `~/.leakcam_wifi`, a wrong passphrase, a 5 GHz-only SSID, a hotspot without data,
  a second 2.4 GHz network for the change.
- USB-C 1 in for the setup; cell connected for the battery steps. Probes: USB-C 1 VBUS meter, VBAT at C15.1.

## Needs (build features and dependencies)

Everything of test040 (BLE, easyflash, the Wi-Fi check), plus the product wake path: RTC / leak wake, BL616 Wi-Fi join
from the stored credentials and the remembered AP (`wifi_link.c`), the K230 SDIO Wi-Fi bridge (test100). Phone:
Android 8.0+, the app's BLE permissions.

(What this test uses; the union over all tests is the feature set the minimal image keeps.)

## Steps

1. **First setup:** credentials erased, USB in; app: Find LEAKCAM -> the board listed -> enter the network -> pairing
   dialog -> check -> "Done". Time from opening the app to Done; the app's status steps match the board's.
2. **On battery:** USB out; the next wake joins the stored network (remembered AP filled on the first join) and
   reaches the server (BL616 server check, test100 step 4), then a K230 session gets an address over SDIO Wi-Fi.
3. **Failures shown, nothing stored:** wrong passphrase, 5 GHz-only SSID, hotspot without data: the app's message
   names the reason; the old network still stored and still joined on the next wake.
4. **Save without checking:** away from the network: stored, the app says it was not checked.
5. **Change network:** a second setup replaces the first; the next wake joins the new one.
6. **Board reset (bond lost):** the board keeps no pairings (user, 2026-10-29), so any reset or sleep loses the bond:
   the app removes its stale bond by itself before every send and pairs again, no Forget by hand.
7. **On battery:** the whole setup over BLE alone, no USB: tests/test116-ble-only-setup (its own test since
   2026-11-01).
8. **Repeats:** 8 setups in a row (the leak verdict's minimum) (alternating two networks): every one Done, BL616 memory steady (mem_leak.py).
9. **Battery in the advertisement (DESIGN.md 5.3.9):** byte 10 of the manufacturer data is the battery in 20 mV
   steps (0xFF none); the scan response still fits (26 of 31 bytes) and the setup is as fast as before.

## Setup mode (DESIGN.md 5.3.1, planned)

- In setup mode (once test120 passed): every setup case starts from the low-power mode (the phone's connection wakes
  the board); the times from opening the app to Done compared with the awake board.

## On battery (`run.py --battery`, added 2026-11-03, not run yet)

8 setups in a row with USB-C 1 out (hands: out at the start, in at the end): each from the full firmware
(`switch_to_setup lost`), the sleeping setup firmware found by the phone (its console is off asleep), Done, back in
the full firmware with the network stored. Times against the USB run above (2 s advertising, not 100 ms). Why: every
run above was on USB, where the setup firmware never sleeps - the path that hid bugs/bug-006.

## Pass

A new board goes from unboxed to a working Wi-Fi wake with only the app; every failure is named in the app and
stores nothing; a stored network is used on battery by the BL616 and the K230; setup works on battery over BLE too
(no USB power gate since 2026-11-01, test116).

## Result

run.py, 2026-10-30, BL616 test firmware (default flags) + the setup app, bench phone (Samsung, Android 13): 18/18.

- Step 1: credentials erased -> Done, stored exactly (length + CRC on the board).
- Step 3: a wrong passphrase is named ("router refused the password", code 33 = no EAPOL 3/4, the SDK's own status:
  its connect indication says 0/0) and offers no Save without checking; an SSID not in the air is named and offers it;
  the stored network stays in both.
- Steps 4, 5: Save without checking stores the new network ("Saved without checking"); a checked setup replaces it.
- Step 6: after a watchdog reset the app removes its stale bond and pairs anew by itself: Done, no Forget by hand.
- Step 8: 10 setups in a row, all Done; BL616 heap steady (free 131104 B before and after, no leak).

**Setup waits** (timeline.py, 5 setups in one boot, s from opening the app; the app's own log times, the board's
console lines on the same clock). The automation types the network in ~1.9 s and presses the pairing prompt at once;
a person adds their own time to those two.

| Stage (what the user sees) | Now | Before (2026-10-30 morning) | What took the time / the fix |
|---|---|---|---|
| Open -> the network screen ("Find") | 0.3-0.85 | 9.7 | a fixed 10 s scan; now the first board leads on, Find goes on behind |
| Typing the network | (user) | (user) | |
| Send -> pairing prompt | 0.8-1.35 | 1.1 | connect, MTU |
| Pairing prompt(s) -> paired | 1.2 | 2.2-2.4 | Samsung asked twice for the board's Security Request; the app starts the bond: one prompt |
| Paired -> "joining" | 0.25 | 1.9 | discovery now runs during pairing; Wi-Fi starts at the BLE connect (was at the commit, 1.3 s) |
| "joining" -> password accepted | 0.85-0.9 | 6.0 | scan at 40 TU/channel (0.6 s, was 2.9 s), connect to the scanned AP (the supplicant scanned again, 2.9 s) |
| -> address | 0.01-0.06 | 3.0 | no lwIP ARP check (0.7-0.9 s); DHCP itself 20 ms in every run since |
| -> Done | 0.11-0.15 | 1.0 | BLE at CONNECTION_PRIORITY_HIGH (the phone's 45 ms interval); internet check 0.07 s |
| **Total, open -> Done** | **6.3-7.7** | **28.5** | |

Step 7, on battery (2026-10-31, hand_step7.py, since 2026-11-01 [test116](../test116-ble-only-setup/run.py); the user on the cable; log hand_step7.log; the USB gate design of then): bonded on USB
power, USB-C 1 out: the app's Find lists 0 boards in 15 s and says "No LEAKCAM found. Check that it is plugged into USB
power ..."; the stored bond gets no connection; USB-C 1 back: found again 15.9 s after the plug (the test firmware's BLE
restarted by command, as in test040 usb-gate): pass, 5 of 5 checks.

Open:
- Step 2 (the stored network used on battery by the BL616's wake and a K230 session) needs the battery wake that joins the
  stored network and starts a session in the test firmware.
- 5 GHz-only and no-data hotspot networks (Setup) not run: no such networks on the bench.
- The hand run on a second phone (another Android version: the bond removal, the single prompt) not done.
- Remaining waits: Send -> prompt (connect) and the fast scan could go too if the app connected and paired while the
  user types, and if the phone passed the network's channel (the scan would cover one channel): app-flow decisions.

## Metrics (**MISSING** on every run: skill leakcam-test-metrics)

Probes: current - USB-C 1 VBUS meter, 10 A range, plugged in with leads shorted first (test102 Setup); cell full, D1 off; voltage - VBAT C15.1: minimum under the test's load (on battery = the cell; on USB the charger rail).

| Metric | Value | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> READY (median of 5) | n/a: setup runs on the BL616 alone, K230 off; the K230 session of step 2 is open | target (test022) | longest step: |
| This part's boot share | n/a: no K230 boot in setup (step 2 open) | - | |
| Test run time | 249 s automated (run.py, 2026-10-30), no setup | - | setup (flashing, plugging, waiting) separately |
| setup time: app open -> Done; first wake: join + server check | app opened -> Done: first 8.0 s, repeats 7.3-9.4 s (10 in a row) | - | % of the top |
| Current idle / during (min / avg / peak) | not metered in this run; the same BLE + check path in test040 on USB, cell full: advertising 63.4, connected 63.1, check peak 86 mA (2026-10-29) | floor (test031) | USB-C 1 VBUS meter, D1 off; VBAT at C15 |
| Voltage under load (min) | n/a: this run was on USB power (then the only setup path; on battery since 2026-11-01, test116); the cell is not loaded | cell protection ~2.4 V (bug-004) | at the probes above |
| Power, energy per operation | n/a for the cell: setup draws from USB (~7 s at 63-86 mA, test040 readings) | - | scripts/energy.py |
| Per day | n/a: once per installation, on USB; the battery wakes of step 2 are open | ENERGY.txt line | n per day |
| Temperature die / board (start / peak / end) | die n/a: K230 off; board 28.0 / 28.2 / 28.1 C (AHT20) (2026-10-30) | K230 limit (datasheet) | chip_temp, AHT20 |
| Memory BL616 / K230 (start / min / end), leak | product pair: full firmware 194-210 KB free after each setup's reset (fresh boots, no leak test: no heap carries over a setup) (2026-11-02); test firmware: BL616 free 131104 / min 105132 / 131104 B, blocks 107 -> 107, deleted 0; BL616 no leak (mem_leak.py, 11 snapshots) (2026-10-30) | no leak; budget (DESIGN.md) | BL616 `mem`, K230 `free`; repeated operations: mem_leak.py over >= 8 cycles (skill leakcam-test-metrics 5b) |
| Image (sizes) | BL616 test firmware 1309616 B (2026-10-30, on the board at the run) | minimal image (rule) | the image this run used |
| Compile flags | K230 kernel -O1 -g, -ffunction/-fdata-sections, --gc-sections; programs -Os -march=rv64imafdcv, sections + --gc-sections, strip, no LTO; BL616 test firmware -Os -g (SDK Kconfig default), no LTO (2026-10-30) | smallest code (rule) | |
| Features over the minimal image | as test040 (BLE 182 KB flash, 14.2 KB static RAM, 18.8 KB heap at run time); this firmware 1309616 B | test008 floor | bytes, boot ms, RAM, current |
| Optimised build (-O3, LTO, -march) | n/a: not an optimisation test (test builds use the default flags: user, 2026-10-29) | the faster one stays | |

## Boot time

The K230 boot is test022; this test records the BL616's wake -> joined -> server check on the stored network, and
whether the remembered AP skips the scan on the second wake.

## Battery energy

Setup is on USB (free for the cell); the battery cost is the wakes' join with the stored network (with test100 and
test102).
