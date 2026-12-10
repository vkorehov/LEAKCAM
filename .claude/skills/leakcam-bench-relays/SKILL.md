---
name: leakcam-bench-relays
description: The LEAKCAM bench relay box - an HM-10 (CC2541, HMSoft V709, BLE name LCRELAY) whose PIO2-5 drive a 4-relay module that switches the LEAKCAM's USB-C 1 wires (D+, D-, CC, VBUS) between the bench PC and the phone - the verified wire-to-relay mapping, unplug/swap sequences, AT commands, the FT2232H debug/serial board used to flash and configure it, and the traps met while building it. Use before switching, testing, reconfiguring or reflashing the relay box, and whenever a test wants to unplug/plug the LEAKCAM or move it to the phone without hands.
---

# LEAKCAM bench relay box

Built 2026-11-08 with the user. Doc + drawing: `~/k230d-hw/LEAKCAM/tests/firmware/bench_relays/WIRING.md`
(`wiring.png`, `draw_wiring.py`). Memory: leakcam-bench-relays-plan.

## 1. Relay mapping (verified one by one by the user, 2026-11-08)

| HM-10 | Relay | USB-C wire switched |
|---|---|---|
| pad 25 PIO2 | IN1 / K1 | green = D+ |
| pad 26 PIO3 | IN2 / K2 | white = D- |
| pad 27 PIO4 | IN3 / K3 | yellow = CC |
| pad 28 PIO5 | IN4 / K4 | red = VBUS +5 V |

- PIO **LOW = relay on = phone side**; HIGH = off = bench PC (NC contacts). All off = today's bench.
- Power-on and after-connect states: `AT+BEFC3C0`, `AT+AFTC3C0` (**the leftmost hex digit is PIO2**; `00F` set
  PIO8-B and every relay came on at power-up).

## Remote over HTTP (user, 2026-11-10: "add remote possibility to relay app", "expose over internal ip")

The relay app (tests/firmware/bench_relays/relay-app, RelayService) listens on the phone's LAN address, port 8765,
while its service runs (foreground, START_STICKY): `POST /run?address=<mac>` with the comma-separated command list as
the body (same as the intent's `cmds`) -> the RESULT JSON; `GET /state` -> connected + address. Header `X-Token`:
the app's own token (files/token, made at the first request), read once with
`adb shell run-as com.relay cat files/token > ~/.leakcam_relay_token` (600, never printed, not in git).
**It keeps itself up (2026-11-19, user: "relay app should be damn up", "it should autostart on wifi join"):** the
bench phone's vendor killer ended the process after a long sleep (no reboot, no exit record) and START_STICKY never
brought it back. Now `Keeper` in RelayService.kt: a persisted one-off job (Wi-Fi required, at least 60 s apart) starts
the service if it is not running and re-arms itself; boot and update re-arm it. Measured: service stopped -> back in 70
s; service stopped + Wi-Fi off 8 s -> back 57 s after, and phone.session_start() got adb at once with no hand. A network
callback with a PendingIntent was tried first: Android delivered it once at registration, then dropped it.
phone.py `_relay_once()` tries HTTP first (the IP from ~/.leakcam_phone) and falls back to the adb intent + logcat.
Measured: a switch 0.3 s over HTTP. The phone's Wi-Fi stays on (user): the HTTP path does not need adb at all.

## 2. Sequences (tools/test-runner/phone.py, verified 2026-11-08)

- **Unplug = K4 (VBUS) alone** onto the phone side: the bench port gives 5 V always (a CC-only unplug via K3 left the
  board powered), the phone gives none while it cannot see CC. The board's console stays (D+/D- still to the PC);
  the board reports `chg=0` (battery) in `metrics`, `chg=1` back on USB.
- To the phone: K4 on, **2 s** (1 s: the board missed the unplug 1 in 3, the phone saw no device; 2026-11-09), then K1 + K2 + K3 on (the phone sees CC and powers + enumerates the board; Android shows
  its UsbConfirmActivity "open LeakCam" prompt).
- Back to the bench: K3 off first (the phone stops its 5 V), 1 s, then K1 + K2 + K4 off.
- On the phone the phone powers the LEAKCAM and does not charge: always swap back.
- **HMSoft resets the pins to its power-on state (BEFC) when the phone disconnects** (a relay switched in one op
  dropped when the op ended). So every step first stores its end state: `AT+BEFC<10 bits, leftmost PIO2, 1 = HIGH =
  off>` (bench 3C0, unplugged 380, phone 000), then **one `AT+MPIO<same bits>` per phase: all relays of a phase
  switch at once** (separate `AT+PIOnv` writes switched them ~0.5 s apart: "not great for stability", user; MPIO
  "now perfect"). `AT+MPIO?` gets no answer over BLE. A power cycle of the box keeps the last stored state.

## 2b. Automation (hands free)

- `phone.hand(action, word)`: for the words in `RELAY_STEPS` (unplugged/battery, plugged/usb, phone, bench) the
  relay box does it (`relay(phases, gaps, times)`) and it returns at once; other words (wet, dry) and a box that does
  not answer fall back to `echo <word> > ~/.leakcam_hand` by hand.
- **The relay app `com.relay`** (tests/firmware/bench_relays/relay-app, its own Gradle project; build with the
  aapt2 override, skill android-bench-phone 6): a foreground service that keeps ONE BLE connection to the box open.
  `adb shell am start-foreground-service -n com.relay/.RelayService --es id <id> --es address A4:06:E9:9D:30:7E
  --es cmds "AT+BEFC3C0,AT+MPIO080,wait:1000,..."` -> logcat tag LeakcamRelay `RESULT <id> {"connect_ms",
  "replies":[{cmd,reply,ms}]}`. relay() installs it when its APK changed, then 0.4-0.5 s per switch from the PC
  (0.13 s on the phone; ~1.7 s with the first connect). `gaps` = ms between phases in one request, measured spacing =
  gap + ~50-80 ms reply; `times` gets each phase's phone ms (test139 sweeps replug timing with it).
- **Never drive it from the LEAKCAM app's test driver** (2026-11-09): BleOp ran each switch as an instrumentation of
  com.leakcam.setup, and Android force-stops the target app when an instrumentation ends ("finished inst"): every
  relay switch killed the app a test was watching (test129 --battery: no battery row after the unplug), ~4 s per
  switch with a connect each. A self-targeted runner in the androidTest manifest never registered (AGP).
- Start state (run_tests.py): no console -> `relay([set()])` before any console read; a board without USB power
  (`battery` lacks "(USB power)") plugged back too; every test's finish calls `phone.plug_back()`.
- Tests that use it: test106, test113, test116, test117, test129 --battery, test132 (USB out/in), test044.
- Check from the board: `bl("metrics")` chg=0/1; from the phone: `dumpsys activity` UsbConfirmActivity after `phone`.

## 3. Talking to it

- BLE: name **LCRELAY**, A4:06:E9:9D:30:7E, HMSoft `AT+MODE2` (AT commands written to FFE0/FFE1 control the PIOs).
  nRF Connect is installed on the bench phone for checks (Samsung's Bluetooth list does not show it). Verified
  2026-11-08: phone -> FFE1 write "AT+PIO20" -> notify "OK+PIO2:0", IN1 on; "AT+PIO21" -> off.
- Serial (wired, for setup): FT2232H port B at **115200 8N1** (the image's default, not 9600):
  `pyftdi` `ftdi://ftdi:2232/2`, venv `~/.local/opt/ftdi-venv`. Answers `OK`, `AT+VERR?` -> `HMSoft V709`.
- Stored settings: `ROLE0` (peripheral; the image came as ROLE1 + IMME1 = a silent central), `IMME0`, `MODE2`,
  `NAMELCRELAY`, `BEFC3C0`, `AFTC3C0`.

## 4. The FTDI board (flashing + serial)

- It is an **FT2232H** (0403:6010) on a PCB labelled for an FT4232H: "ADBUS" pads = channel A, **"CDBUS" pads =
  serial port B**, "BDBUS" pads = channel A's ACBUS (wiring serial to "BDBUS" got no answer - my mistake).
- Its VIO pads must be wired to the board's 3.3 V regulator, else no pin moves (it then also enumerated as FT4232H).
- Flashing: ADBUS0 -> pad 7 DC, ADBUS1 -> pad 8 DD, ADBUS2 -> pad 11 RESET_N, GND;
  `~/k230d-hw/LEAKCAM/tools/cc-debugger/ccdbg.py id|read|erase|write|verify` (write+verify ~4 min). Image: HMSoft
  V709 full 256 KB (Jason2866/CCLoader `Bin/CC2541hm10v709.bin`). The original firmware was debug-locked: gone.
- Keep the FTDI board on the Mac's USB while the box runs (an unpowered FTDI can hold RESET low); touching channel A
  (MPSSE open/close) resets the HM-10 - only for flashing.
- No OTA: HMSoft has no BLE update (only `AT+SBLUP` serial). Real OTA = own firmware with TI OAD (IAR) or another
  controller (ESP32).

## 5. CC2541 debug-protocol traps (ccdbg.py)

- RESET_N lags (RC on the module): enter debug mode with waits.
- DEBUG_INSTR answers after one group of 8 DC pulses; CHIP_ERASE / BURST_WRITE need the "DD high -> 8 pulses" poll.
- `WR_CONFIG 0x22` (DMA_PAUSE off) or the DBG_BW DMA never runs; MEMCTR bank = the low 3 bits.
- Keep USB transfers small (64 bytes of reads per flush): ~600 KB in one write timed out.

## 6. My own process rules from this build

- Hold a pin for metering with a script whose **python PID** I kill (not the `cd && nohup` wrapper: three holders
  kept fighting and blocked the port).
- Ask before every paper print (memory confirm-before-printing).
