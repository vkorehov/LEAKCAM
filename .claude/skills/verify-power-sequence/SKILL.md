---
name: verify-power-sequence
description: Verify a board's power-up, power-down and power-cycle behaviour rail by rail and prove the controlling firmware can actually do it, as the last step of a schematic/PCB review. Extracts the EN/PG chain from the schematic netlist, takes soft-start/PG/discharge timings from the regulator datasheets, simulates cold start, power-down decay, restart after a gap and back-feed from always-on pins into switched rails, checks the result against the SoC vendor's sequencing rules, then writes proof-of-concept firmware for the power-owning MCU (and the SoC-side agent) against the real vendor SDK and compile-checks it without the vendor toolchain. Use when asked to verify startup, power sequencing, power cycling, sleep/wake, "can software power-cycle everything", or to write PoC power-management firmware, or after review-altium-schematic finishes. Reference run: LEAKCAM (BL616 owns K230D power; TPS62823/TPS63802 chain), 2026-09-23, output in ~/k230d-hw/LEAKCAM/firmware.
---

# Verify power sequencing and prove it with PoC firmware

Companion to `review-altium-schematic` (netlist, domains, standby) and `analyze-altium-pcb`.
The schematic review answers "is every rail there and on the right net"; this skill answers
"does it come up, go down and come back up correctly, and can the firmware drive it".

## 0. What this found that the schematic review missed (LEAKCAM, 2026-09-23)

Each of these passed a pin-by-pin schematic review and would only have shown up at bring-up:

- **Asymmetric discharge.** TPS62823 has active output discharge; TPS63802 has none. After
  power-off the 0.8 V core died in 0.5 ms while 1V8/3V3 lingered 0.6-3.7 s. A restart inside that
  window brings the core up AFTER the IO rails: the exact order the K230 guide forbids. The cold
  start was perfect, so only a power-down + restart simulation catches this.
- **Back-feed through pull-ups.** Pull-ups on the MCU<->SoC lines went to the SWITCHED rail. Any
  always-on MCU pin driven high (UART TX idles high!) powered the dead rail to 2.9 V through 10 k.
- **The SDK console sits on the link pins.** Vendor dev-board default console = the same UART pins
  the board uses for the SoC link. Boot logs would go into the unpowered SoC.
- **A sensor node at a non-logic level.** A 1 M/1 M divider idles at VDD/2, between VIL and VIH.
- **Deep-sleep wake pins are few.** BL616 HBN wakes only on GPIO16-19, RTC and ACOMP; the leak line
  was GPIO20. Saved by the analog comparator (ACOMP on ADC0 = GPIO20), found in an SDK example.
- **Every wake event must land on a wake-capable pin.** List each event that has to wake the MCU
  from its deepest mode (leak, USB plug, button, RTC) and check its pin against the mode's wake
  sources: BL616 HBN = GPIO16-19, RTC, ACOMP0/1, and ACOMP selects ADC_CH0-7 only. LEAKCAM put
  charger PGOOD on IO27 (ADC_CH10): no USB-plug wake possible. Fix was a two-net swap on the module
  (PGOOD to IO03 = ADC_CH3, K230_PWR to the free IO30), found by checking pin capability, not
  netlist connectivity.
- **Deep sleep releases pads.** In HBN every non-AON pad stops driving, so the SoC enable falls to
  its pull-down: the SoC can only run while the MCU is awake.
- **SoC pin default functions.** K230 GPIO2 is JTAG_TCK at reset: heartbeat must be edges, and the
  device tree must mux it.
- Things that looked like problems and were not: module-internal RC on CHIP_EN (read the module's
  own internal schematic before asking for a capacitor), SoC PMU cold-start input already pulled up.

## 1. Extract the chain from the netlist

Use `review-altium-schematic/scripts/altium_sch_netlist.py` on every sheet, then for each regulator:
- output rail: follow SW -> inductor -> other inductor pin's net (buck), or the VOUT pin;
- voltage: FB divider values (`altium_sch_edit.py --show R..` for the Comment) x Vfb;
- EN source and PG destination; **which rail each PG pull-up goes to** (LEAKCAM: to K230_PWR, so
  every EN falls together on power-down);
- reset network: pull-up rail, R, C, and anything else that can hold reset (FET from the MCU);
- capacitance per rail: sum of the capacitor values on the net (`bom_from_sch.py --txt` gives values).

Draw it as one ASCII block in the report. Say which facts are from the netlist.

## 2. Datasheet table, one row per regulator (quote, don't recall)

`pdftotext -layout` then grep `soft|tSS|discharge|PG|EN|UVLO|threshold|delay`:

| Field | Why |
|---|---|
| EN rising/falling threshold, internal pull-down? | can the driving rail enable it; RC delays |
| enable-to-switching delay, soft-start time | timeline |
| PG threshold, PG rising delay, PG when disabled | chain timing; does PG drop instantly on EN low |
| **output discharge yes/no, current** | power-down order and restart gap |
| shutdown current into VOUT | if no discharge, the rail is held by its own caps |

Then the SoC vendor's sequencing sentences verbatim (hardware design guide "Power-Up Sequence"),
and the MCU's own power-on timing table (supply ramp, CHIP_EN delay, strap setup/hold). Save PDFs
and the guide text next to the project (`~/k230d-hw/` in the reference run).

## 3. Simulate

Copy `scripts/power_sequence_template.py` next to the project and edit three things: the `C` and
`VT` dicts (from step 1), the regulator classes (timings from step 2), and the wiring in `run()`.
It prints four sections; all four are needed:

1. **Cold power-up**: 10 %/90 % time per rail, reset crossing, each vendor rule PASS/FAIL.
2. **Power-down**: time for each rail to fall below 10 %. Off-state loads are unknown: sweep light
   (tens of uA) and typical (0.3-0.5 mA), and state the assumption.
3. **Power-cycle**: off-gap sweep (10 ms ... 5 s) -> does the first rail still come up first? This
   gives the minimum off-time the firmware must enforce.
4. **Back-feed**: always-on pins driven high into pull-ups to switched rails -> steady rail voltage
   and current. List every such pull-up by designator.

Then walk the MCU's sleep modes: for every event that must wake it (leak, USB plug, button,
timer), confirm the pin is a wake source in the deepest mode used (not just "an interrupt pin").
Also confirm the event has a hardware signal at all: a sensor with no interrupt/alert pin (LEAKCAM:
AHT20 humidity) can only be polled on RTC wake-ups, so cost the polling (awake time x MCU current
per wake / period) and check the sensor datasheet's supply filter and pull-up rail requirements.
Then: which pads keep driving in each mode (datasheet + SDK
`*_hbn.h`/`*_pds.h`), what the SoC enable and reset do when they are released.

## 4. PoC firmware against the real SDK

- Get the SDK from GitHub, never from memory: headers for GPIO/UART/timer/comparator/PM, the
  dev-board `board.c` (console pins!, pin setup examples), and the closest `examples/` (for BL616:
  `examples/pmu/bl616/hbn_acomp`, `hbn_rtc`, `hbn_io_wakeup`; SDIO Wi-Fi: `examples/wifi/sdio_wifi`).
  The GitHub tree API (`/git/trees/master?recursive=1`) finds them in one call.
- Structure that worked: `board_pins.h` (pin map with the reason for each pin), `soc_power.c`
  (init safe state, power_on with discharge wait + rail check + reset release, power_off with pin
  parking first), a framed text link (`$CMD,arg*XX\n`, drop noise), wake/sleep module, `main.c`
  state machine (session, heartbeat watchdog, **reset-first recovery then power-cycle**, retries,
  persisted flags across deep sleep).
- SoC side: a small Linux daemon using the GPIO character-device ioctls (no libgpiod dependency)
  and termios; sync + remount read-only before reporting HALTED.
- Build files mirror the SDK example (`CMakeLists.txt` with `target_sources(app PRIVATE ...)`,
  `Makefile`, `Kconfig`, `defconfig` moving the console off the link pins).

## 5. Verify the code without the vendor toolchain

- `scripts/sdk_syntax_check.sh SDK TARGET "DEFINES" SRC_DIR files...` compiles each file to an
  object against the SDK headers with the clang in the `ziglang` pip package (throwaway venv),
  auto-adding include dirs for missing headers. For BL616: target `riscv32-linux-musl`, defines
  `-DBL616 -DARCH_RISCV`. Sparse-clone the SDK first:
  `git clone --depth 1 --filter=blob:none --sparse <sdk>; git sparse-checkout set drivers/lhal
  drivers/soc/<chip> drivers/sys bsp/board/<board> bsp/common components/utils components/os`
  (directories only; a file path aborts `sparse-checkout set`). Do not `git grep` a blobless clone:
  it downloads blobs one by one and hangs; grep the checked-out files.
- Host-test the link protocol: compile the MCU parser with a stub UART header and feed it frames
  built by the agent's own formatter, plus noise, bad checksums and over-long lines.
- SoC agent: native build with `-Wall -Wextra -Werror` (catches real truncation bugs).
- BLE code: pass the stack's own build defines (from the SDK's `ble_common.cmake`, e.g. `CONFIG_CON`,
  `CONFIG_BT_CONN`, and the FreeRTOS `configMTIME*` addresses from `components/os/freertos`) and its
  include list (`blestack/CMakeLists.txt`). Treat `-Wshift-count-overflow` in UUID macros as a bug:
  `BT_UUID_128_ENCODE`'s last field needs a 64-bit literal (LEAKCAM hit this).
- Say plainly what was not done: linked, flashed, run on hardware.

## 6. Report

Lead with what breaks (sequence violations, back-feed), then what the firmware must do, then
optional hardware changes with their cost and whether they are needed for correctness, then a
bring-up checklist of the facts only a scope can settle (MCU reset-default pad state, real rail
decay with everything plugged in, wake reason surviving the deep-sleep reboot, sleep current,
SoC boot time). Put the simulation, firmware and README in the hardware repo under `firmware/`.
