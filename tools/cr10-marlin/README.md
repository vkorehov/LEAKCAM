# CR-10 firmware: Marlin 2.1.2.8 with inductive-probe bilinear leveling

Creality CR-10 (300 x 300 x 400) with an inductive probe on the Z-min input.

**Board since 2026-12-07: BigTreeTech SKR Mini E3 V3.0** (STM32G0B1, TMC2209 over UART), fitted by the user in place
of the Creality Melzi V1.1.2 (ATmega1284P). The files here are now the SKR build; the Melzi build is in git history
(last: firmware.hex of 2026-11-03). Plug map, photos and both boards' documents: `skr-swap/`.
The loud fan while the bed heats is the power supply's own fan (user, 2026-12-08): it follows the supply's load,
no board output or firmware setting switches it. The bed is switched by the external MOSFET module kept from the old setup (user, 2026-12-08); the board's `HB`
output only drives that module, so the bed current does not pass through the board.

Probe wiring (user, 2026-12-02, from memory; voltages not measured): the sensor is fed from 12 V and its output
goes through a resistor divider to a logic-level signal on the Melzi Z-min endstop input. Only the firmware side
was checked by us (`M119`). Before moving to a 3.3 V board, measure the divider output in the "far" state.
On the SKR the Z-STOP socket carries only the probe's GND (left pin) and signal (right pin); its 12 V comes by a
separate wire (`skr-swap/1_new_board_plug_map.jpg`).

Probe dropout, 2026-12-18 11:35 (base print): the probe's light went out, `G28` drove Z down past the bed without a
trigger (60 s "busy"), the user stopped the printer (USB dropped, OctoPrint "Offline after error"). Moving the
wiring beside the sensor brought the light back: an intermittent joint there (cold solder suspected), not the
board or the firmware. Before any homing after such a fault: `M119` with metal under the probe must read
`TRIGGERED`, without it `open`.

Hot-end leak, 2026-12-18 (small-parts plate, PETG): two prints came out short / stopped extruding after 2-3 layers,
the gears chewed the filament and plastic was found up in the PTFE tube. The log ruled out temperature (240 +-0.6 °C,
heater 45-65 %) and retraction (0.8 mm, ~35 per layer). Cause: the nozzle did not seal against the bi-metal heat break
inside the block, plastic leaked between them (and up round the heat break), and the heat break was a little bent.
Fix: clean, nozzle in fully then back 1/4-1/2 turn, heat break down onto it, hot-tighten the nozzle (~260 °C, about
3 N·m, block held with a second spanner), then a paper test. A bent heat break does not seal: replace it.

Jam again, 2026-12-22 (found by the user, cleaned and reassembled): (1) the PTFE tube did not reach the heat break's
copper end: in the gap the soft plastic spreads to the tube's full bore, cools and plugs (also how plastic gets up
the tube); (2) the extruder's drive gear was not fastened and turned freely on the motor shaft, so the filament
stopped while the motor ran; (3) melted plastic in the tube at the extruder end too. Fix: the tube pushed down hard
onto the heat break (cut square) before the coupling is locked, the gear's grub screw on the shaft's flat and tight.
After such a rebuild: at print temperature mark the filament 120 mm above the extruder, extrude 100 mm slowly and
check 20 mm is left (E 140), then a paper test.

Filament runout input (found 2026-12-07 when the board came out): two black wires are soldered on the back to the
unfitted 3-pin socket position `EXT-A2` (5 V / GND / A2 = PA2, Arduino pin 29; Creality's layout in
`skr-swap/datasheets/`). The 2020 firmware (the 1.1.9 backup, disassembled) sets A2 as an input with pull-up, prints
it as `filament:` in `M119` and, while printing, starts a filament change after 6 low readings in a row. Marlin
2.1.2.8 here has no `FILAMENT_RUNOUT_SENSOR`, so the input has been unused since 2026-10-11. Which two pads the wires
are on (GND + A2 expected) and what is at their other end were not checked.

Hot end warm when idle (found and fixed by the user, 2026-12-08): since the printer was built the LED strip took
its plus from the hot-end heater's minus wire, so with the heater output off it was fed through the heater: 2 V across
the `E0` screws idle (0.56 A, ~1.1 W in the 3.6 ohm cartridge), the hot end climbed from 21 to a steady ~35 C within
minutes of switch-on while the bed stayed at 21 C (also in the Melzi's log, 2026-11-29: T 35.2 / B 19.4). Both boards
tie every output's plus to the 12 V rail and switch the minus side, so a load must never hang on a heater's minus wire.
Rewired; the thermistor, the cartridge and both boards were not at fault.

## The old board (Melzi, removed 2026-12-07)

- Creality Melzi, ATmega1284P (signature 1E 97 05).
- Optiboot bootloader: it answers at 115200 baud and occupies the top 1 KB (0x1FC00).
  That leaves 130048 bytes for the firmware.
- `backup_marlin_1.1.9_2020-05-29.hex` is the full 128 KB flash read before the upgrade (2026-10-11):
  Marlin 1.1.9, 3-point leveling, EEPROM disabled.

## Configuration

Built from the official example `config/examples/Creality/CR-10/CrealityV1`
(MarlinFirmware/Configurations, branch release-2.1.2.8). `Configuration_adv.h` differs only in the fan options, the bed heating watch and the autotune cycle limit below.
`Configuration.h` changes:

| Setting | Value | Why |
|---|---|---|
| FIX_MOUNTED_PROBE | on | inductive probe, no servo |
| NOZZLE_TO_PROBE_OFFSET | { -47, -3, -2.25 } (hot paper test 2026-12-22, see below; -1.85 from 2026-12-19; -1.90 tried 2026-12-20 for more first-layer squash: the first layer clogged and lost clusters of lines, `M851 Z-1.85` + `M500` the same day; -2.15 on 2026-12-18, -2.35 before) | X/Y measured from the old firmware: after G28 the nozzle stood at X197 Y153 with the probe over 150,150 (G30 agreed); Z by a paper test (2026-11-21: 100 °C bed, nozzle 240 °C; the old -1.65 left the first layer in the air) |
| Z_MIN_ENDSTOP_INVERTING, Z_MIN_PROBE_ENDSTOP_INVERTING | true | the probe reads open far from the bed (M119 checked before the first homing) |
| AUTO_BED_LEVELING_BILINEAR | on, 5 x 5 | follows a warped bed (the old 3-point only tilted a plane) |
| Z_SAFE_HOMING | on | Z homes with the probe at the bed centre |
| X_BED_SIZE, PROBING_MARGIN (LEFT, BACK) | 300; 20 (22, 10) | the plate, measured with the nozzle, reaches 7.8 mm left of X0 and 10 mm past Y300; the mesh keeps 2 cm from its edges and is centred on it (the probe reaches X 273 at most) |
| TEMP_SENSOR_0; HOTEND0_BETA, HOTEND0_SH_C_COEFF | 1000 (custom); 4630, 9.5729e-08 | Marlin's table 1 (EPCOS 100k) ends at 320 °C, too short for a 320 °C cutoff. The custom thermistor computes the same curve: beta and Steinhart-Hart C fitted to table 1, within 1.3 °C from 25 to 320 °C, so PID and calibration stay valid |
| HEATER_0_MAXTEMP, HOTEND_OVERSHOOT; BED_MAXTEMP | 320, 20; 130 | nozzle settable up to 300 °C (only with an all-metal heat break; a PTFE liner stays at 240), bed up to 120 °C (insulated) |
| SHOW_BOOTSCREEN | off | frees flash for the custom thermistor math |
| FAN_MIN_PWM; FAN_KICKSTART_TIME, FAN_KICKSTART_POWER (Configuration_adv.h) | 51; 100 ms, 255 | the 5015 part-cooling blower stalls below 20 % (S51): M106 1..255 is mapped onto 20..100 %, 0 stays off, and every start from standstill gets 100 ms at full power |
| DEFAULT_KP/KI/KD | 24.43 / 2.48 / 60.11 | PID autotune `M303 E0 S240 C8 U1` with the part fan at 50 % on 2026-12-19 after a new heater block, nozzle and thermistor (cycles 236-244 °C, bias ~120/255; saved, M301 read back). Before: 29.74 / 3.68 / 60.07, autotune on 2026-12-08, on the SKR and after the LED strip came off the heater wire (holding 240 C took bias ~152-156 of 255). Before: 27.25 / 3.39 / 54.69 on 2026-11-23 after the 12 V 40 W heater replaced the ~29 W one (heats ~3 °C/s). Before: `M303 E0 S230 C8 U1` on 2026-10-26 after the Kapton air baffle was removed: holding 230 °C takes ~60 %; on 2026-10-20 with the baffle 30.30 / 2.82 / 81.29, ~58 % (bias ~144/255; ~80 % without the baffle on 2026-10-19), 25 -> 230 °C in 164 s. Bed `M303 E-1 S80 C4 U1`. The insulated bed needs about 10 min per cycle, and C8 runs into Marlin's autotune timeout |
| SLIM_LCD_MENUS | off since the SKR (2026-12-07) | was needed to fit the Melzi's 130048 bytes |
| MOTHERBOARD; SERIAL_PORT, SERIAL_PORT_2 | BOARD_BTT_SKR_MINI_E3_V3_0; 2, -1 | the new board; -1 is its USB port (COM4 on the PC, was COM3) |
| X/Y/Z/E0_DRIVER_TYPE; X_CURRENT, Y_CURRENT (Configuration_adv.h) | TMC2209; 580 mA (Z 580), E 650 | X/Y/Z: Marlin's CR-10 example for the SKR Mini E3 2.0; E 650 from the example; 800 from 2026-12-19 (user, while chasing a no-flow after the hot-end rebuild; also tried and reverted on 2026-12-18), back to 650 on 2026-12-22 (user: the extruder motor may overheat; `M906 T0 E650` + `M500` through OctoPrint during a print, config changed, not reflashed); directions unchanged |
| DEFAULT_BED_KP/KI/KD | 150.54 / 28.51 / 529.92 | `M303 E-1 S100 C8 U1` on the SKR on 2026-12-08, door closed, started from a bed held 3 min at 100 °C; the 8 cycles took under 10 min. Its log was lost (the SSH link to the PC stalled), only the saved result was read back. Before, on the Melzi: 217.48 / 42.78 / 737.03 (2026-11-01) |
| FILAMENT_RUNOUT_SENSOR | on, low = no filament, pull-up | the two black wires from the Melzi's EXT-A2, now on E0-STOP (PC15 + GND); `M412 S0` + `M500` turns it off |
| STEALTHCHOP_E (Configuration_adv.h) | off (2026-12-19) | the extruder runs spreadCycle (`M569 S0 E` + `M500` on the printer, user): in stealthChop with no HYBRID_THRESHOLD the TMC2209 is weak at speed on 12 V, the Bowden extruder quietly lost steps and the prints were slightly under-extruded since the SKR (2026-12-07); X/Y/Z stay stealthChop |
| E0_AUTO_FAN_PIN (Configuration_adv.h) | FAN1_PIN | hot-end fan on FAN1: on above 50 °C |
| USE_CONTROLLER_FAN, CONTROLLER_FAN_PIN, CONTROLLERFAN_SPEED_ACTIVE, CONTROLLER_FAN_EDITABLE (Configuration_adv.h) | on, FAN2_PIN, 0 (off), on | box fan on FAN2 **on again since 2026-12-13: `M710 S255 I0 A1` + `M500` on the printer** (EEPROM; 100 % while a motor or the bed heater is on, off 60 s after; user: without it the power supply's own fan starts, which is far louder). The firmware default is still 0, so `M502` turns it off again. Before: off, "super noisy" at 30 % and at 100 % (user 2026-12-08, `M710 S0 I0`). `M710 S<0-255>` + `M500` would run it while a motor or the bed heater is on. The drivers run on the board's passive heatsink (user: enough at these currents); the bed current goes through the external module, not the board |
| SDCARD_CONNECTION (Configuration_adv.h) | ONBOARD | the card slot is on the board now |
| LIN_ADVANCE, ADVANCE_K (Configuration_adv.h) | on, 0 | pressure advance, on since 2026-12-20 (user): thin features printed with air between their two beads, because the Bowden tube's spring leaves short runs after a retraction short of plastic. K 0 = no effect until calibrated; `M900 K<value>` sets it (not stored by the firmware default: the slicer's filament preset sends it), `M900` reads it. The extruder driver stays in spreadCycle (`M569 S1 X Y Z` only), which pressure advance needs. |
| EMERGENCY_PARSER (Configuration_adv.h) | on | M112 / M108 act at once |
| BINARY_FILE_TRANSFER, CUSTOM_FIRMWARE_UPLOAD (Configuration_adv.h) | on | later firmware goes over USB, see Flash |
| EEPROM_AUTO_INIT | on | a foreign EEPROM (the factory firmware's) is replaced by the defaults |
| WATCH_BED_TEMP_PERIOD (Configuration_adv.h) | 180 s (example 60), +2 °C | the bed gains only ~2 °C/min near 95-100 °C (enclosure open) and Marlin stopped with "Heating failed" while heating to 100/110 for ABS (2026-11-01); the runaway check while holding (THERMAL_PROTECTION_BED_PERIOD 20 s) is unchanged |
| MAX_CYCLE_TIME_PID_AUTOTUNE (Configuration_adv.h) | 60 min (Marlin default 20) | the bed autotune (M303 E-1) at C8 timed out per cycle |
| EEPROM_SETTINGS | on (from the example) | M500 saves offsets and the mesh |

Old Melzi (Creality V1.1.2) driver currents, measured 2026-12-19 for comparison: A4988 drivers, 0.1 ohm sense resistors
(schematic), so I_peak = Vref x 1.25. Vref on the trimpots (RP4 = E, by the E plug; `skr-swap/5_old_board_e_vref.jpg`):
E 0.90 V = 1.13 A peak = 0.80 A RMS; X/Y/Z 0.75 V = 0.94 A peak = 0.66 A RMS. The SKR's E 800 mA RMS (2026-12-19 to
2026-12-22) matched it; 650 mA (2026-12-07 to 2026-12-19, again since 2026-12-22 against the motor's heat) is ~19 % less;
the slight under-extrusion after the swap was in stealthChop, the extruder runs spreadCycle since 0885cf8f0. X/Y/Z run 580 mA (12 % less).

Steps/mm 80 / 80 / 400 / **140** (since 2026-12-18, user: tried after short PETG parts on the SKR; M92 E140 + M500 on the printer). X, Y, Z are confirmed from the old firmware. E is for the dual-gear extruder: the old firmware's
backup has 142, not the example's 95, which gave a third too little plastic. Measured with the Bowden tube unhooked:
200 mm commanded gave 204.2 mm, so 142 x 200 / 204.2 = 139.08 (140 until 2026-10-26, then 139.08 until 2026-12-18; not re-measured on the SKR). Also kept: 115200 baud, the stock LCD with the SD card.

## Build

```
pip install platformio
# Marlin 2.1.2.8 source; copy the four files here into Marlin/
pio run -e STM32G0B1RE_btt_xfer   # -> .pio/build/STM32G0B1RE_btt_xfer/firmware.bin (211260 bytes on 2026-12-20, 40.9 % of the flash)
```

The first build downloads about 1.5 GB of STM32 tools into `~/.platformio`.

## Flash

The SKR's bootloader takes `firmware.bin` from the root of the microSD card at power-on or reset and renames it
`FIRMWARE.CUR`. The factory firmware (Marlin bugfix-2.0.x of 2022-10-11, Ender-3) had no binary transfer, so the
first flash (2026-12-07) went by carrying the card to the PC. Since then over USB, a card must be in the board:

```
python -u skr_upload.py COM4 firmware.bin     # on the PC; needs pyserial and Marlin's MarlinBinaryProtocol.py beside it
```

It sends the file to the card with Marlin's binary transfer (`M28 B1`, ~35 KiB/s, 211 KB in about 6 s) and reboots
with `M997`; `M115` then shows the new build time. Done on 2026-12-08 (build of Dec 7 23:50:51) and 2026-12-20 (build of Dec 20 17:21:28, pressure advance; `M503` before and after: every stored setting kept, `M900 K0.00` new). Without a card the
transfer hangs and leaves the board deaf to plain commands until the script is run again. `M20` lists only G-code
files, so it never shows `firmware.bin` / `FIRMWARE.CUR`. (The Melzi was flashed with avrdude over COM3.)

After the first flash: `M502` then `M500` (initialise the EEPROM), and `M119` with the probe far from the bed
must show `z_min: open` before any homing. The EEPROM keeps the probe offset and the mesh across reflashes of the
same version (check with `M501`, `M851`).

Z offset by a paper test: heat the bed (80 °C) and the nozzle (150 °C), then:

1. `G28`, `M420 S1`, nozzle to X150 Y150, `M211 S0`.
2. Lower in 0.05-0.1 mm steps until a sheet of paper still slides in but the nozzle holds it a little.
3. `M851 Z<old offset + that step>`, `M211 S1`, `M500`.

On 2026-10-11 this went -1.65 -> -1.95; after the nozzle and heat-break swap -1.75; on 2026-10-12, after a fresh G29, -1.85;
on 2026-10-19, after the bi-metal (Ti + Cu) heat break and a new heatsink fan, fresh G29: paper drag at -2.05, set to -2.15
(the user wants more squish). On 2026-11-21 the ABS first layer had holes: paper test on the 100 °C bed with the nozzle at
240 °C, no drag at -2.15 and -2.25, drag at -2.35: set to -2.35. EEPROM holds it (M501 + M851 checked), the G29 mesh too.
On 2026-12-18, after the leaking hot end was cleaned and the nozzle hot-tightened onto the heat break: 80 °C bed,
nozzle 240 °C, loose at Z 1.0 / 0.5 / 0.3, drag at Z 0.2 (with -2.35): set to -2.15 (M500, M851 read back).
On 2026-12-19, after a new heater block, nozzle and thermistor (the hot end jammed again, heat break cleaned): 80 °C bed,
nozzle 240 °C, loose at Z 3 / 1 / 0.5, slight drag at 0.3 and 0.25, light drag at Z 0.2 (with -2.15): -1.95 saved; then, after wiping an oozed drop off the tip, the paper
did not fit at Z 0 (-1.95) and had a good drag at Z 0.1: set to -1.85. Wipe the hot tip before judging the drag.

On 2026-12-22, after the jam (PTFE tube reseated onto the heat break, drive gear fastened): the first layer of the
base tore off at the start. 80 °C bed, nozzle 150 °C then 240 °C (judge only hot), with -1.85: paper free at Z 0, -0.1,
-0.2, -0.3, light drag at Z -0.4: -2.25 saved (M851 + M500, read back). The nozzle sat 0.4 mm higher than before the
rebuild: the nozzle / heat break stack came out longer, so a paper test after every hot-end rebuild.

`firmware.hex` here is the current build. Restore the old firmware: the same command with the backup file.

## Printing

Start G-code: `G28` then `G29` (probe the 5 x 5 mesh) before every print, or `G28` + `M420 S1` to reuse the
mesh saved with `M500`.
