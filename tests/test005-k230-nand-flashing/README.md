# test005: K230 NAND flashing

Status: **pass** (2026-12-20): the full image flashes to NAND with our own burn loader and boots, both file systems
with their files; run.py (5 boots) last run 2026-11-11.

Every flash: [firmware/k230_board/flash_nand.sh](../../firmware/k230_board/flash_nand.sh) (pad check, the K230 into
its ROM's USB boot, erase 0..248M, write the kdimg) with the burn loader built by
[firmware/k230_board/burn_loader.sh](../../firmware/k230_board/burn_loader.sh) (once per SDK tree, after install.sh).

## Setup

`burn_loader.sh` once, then `flash_nand.sh` (pad check, USB boot through the BL616, erase 0..248M, write the kdimg).

## Needs (build features and dependencies)

K230 burn tool (k230_flash_cli); our burn loader: burn_loader.sh, uboot/kburn_oob.py, uboot/burn_board.py,
uboot/dts/k230d_leakcam_burn.dts, uboot/configs/k230d_leakcam_burn_defconfig; flash_nand.sh; check_pad_voltage.py;
k230_usb_boot.py.

(What this test uses; the union over all tests is the feature set the minimal image keeps.)

## Steps

1. Full image to NAND (pad check OK).
2. Re-flash a booting board without the B1 short (`pt_boot1 high` + reset).
3. Re-flash over an old image (the range is erased first).
4. 5 NAND boots of the flashed image, list /sdcard/app (run.py).

## Pass

Every step passes: the image is written, the ROM falls back to USB boot without the B1 short, UFFS mounts after a
re-flash, the image boots 5 of 5.

## Result

- Full image written to NAND with the pad check OK; boots (test006) (2026-10-17).
- Re-flash of a booting board needs no B1 short: `pt_boot1 high` + reset makes the ROM fall back to USB boot
  (2026-10-17).
- Re-flash over an old image works only with the range erased first; `flash_nand.sh` erases 0..248M (2026-10-18).
- 5 of 5 NAND boots of the flashed image, /sdcard/app holds leakcam_wake 5181000, leakcam_stream 1030880,
  leakcam_change.kmodel 211488, leakcam_hist 100376, memtest 67120, leakcam_agent 87552 bytes (2026-10-25, run.py).

- The image's /bin and /sdcard (UFFS images with spare bytes) need our burn loader: the one inside k230_flash_cli
  v0.0.8 fails on any such part longer than one USB chunk, and a U-Boot loader must place the UFFS tags in the
  kernel's spare layout, not U-Boot's (2026-12-20; HISTORY.md).
- Flash 30 s: erase 8 s, write ~20 s; the loader reads every written page back. 9 of 9 flashes in a row booted with
  /bin's 5 files and /sdcard's revision.txt, 0 bad blocks, 0 pages re-read (2026-12-20).
- The loader must enumerate at high speed: its USB start stays off the bus 300 ms (`uboot/burn_board.py`). With
  U-Boot's 20 us the bench host (Mac M3 + VM) made it full speed: writes cut inside records, or the loader on another
  port than the flasher waits on (a step silently skipped). flash_nand.sh fails a step whose end is not in the log.
- The loader's console is on /dev/ttyACM1 while flashing (the BL616 listens in `k230 usbboot`).

Open:
- One full flash before the fix left the SPL without a boot table (`not toc exit: -7`); a silently skipped step is
  the likely cause, not proven (its console was not readable then). Not seen in the 9 flashes since.

## Metrics (**MISSING** on a re-run: skill leakcam-test-metrics, every value at its maximum)

Probes: current - USB-C 1 VBUS meter, 10 A range, plugged in with leads shorted first (test102 Setup); cell full, D1 off; voltage - VBAT C15.1: minimum under the test's load (on battery = the cell; on USB the charger rail).

| Metric | Value (typical / max) | Top / budget | Note |
|---|---|---|---|
| Boot, power-on -> app init (median / max of runs) | pt_run -> msh 0.64 / 0.64 s (median / max of 5; SPL 0.16, OpenSBI 0.24, RT-Smart 0.25, mounted 0.63, msh 0.64); longest step to mounted 0.38 s (2026-10-25, run.py) | test022 | longest step: |
| This part's boot share | n/a: flashing is not part of a boot; the mounts take 0.31 s (test022) (2026-10-25) | - | |
| Test run time | 93 s automated (run.py, 2026-10-25), no setup | - | setup (flashing, plugging, waiting) separately |
| Speed / rate against the top | flash speed: test019 (2026-10-25) | SPEEDS.txt | % of the top |
| Current floor / typical / peak | NAND boot to msh idle 0.220 A (test006, 2026-10-25); flashing: USB boot, rails on 207 mA (test019), NAND programming 235-236 mA (test017) (recorded readings, no new reading) | floor (test031) | at the probe above |
| Voltage under load (min) | VBAT 4.36 V min (K230 ADC ch 1, test023 calibration, 5 samples; on USB: the charger rail, not the cell) (2026-10-25) | cell protection ~2.4 V (bug-004) | at the probes above |
| Power, energy per operation | n/a: flashing runs on USB power (2026-10-25) | - | scripts/energy.py |
| Per day | n/a: a factory / update step (2026-10-25) | ENERGY.txt line | n per day |
| Temperature die / board (start / peak / end) | die 36.7 / 39.8 / 39.2 C; board 31.8 / 31.8 / 31.7 C (AHT20) (2026-10-25) | K230 limit (datasheet) | chip_temp, AHT20 |
| Memory BL616 / K230 (start / min / end), leak | BL616 free 208608 / min 204396 / 208608 B, blocks 14 -> 14, deleted 0; K230 heap available 7025152 B steady; leak: n/a, 5 snapshots (mem_leak.py needs >= 8 cycles) (2026-10-25) | no leak; budget (DESIGN.md) | BL616 `mem`, K230 `free`; repeated operations: mem_leak.py over >= 8 cycles (skill leakcam-test-metrics 5b) |
| Image (sizes) | not recorded at the time (before the metrics rule) | minimal image (rule) | the image this run used |
| Compile flags | not recorded at the time (before the metrics rule) | smallest code (rule) | |
| Features over the minimal image | n/a: flashing writes the image itself; its contents are the other tests' features (2026-10-25) | test008 floor | bytes, boot ms, RAM, current |
| Optimised build (-O3, LTO, -march) | n/a: hardware-bound (NAND erase/program and USB 2.0 rates): compiler flags do not change the result (2026-10-25) | the faster one stays | |

## Boot time

n/a: flashing.

## Battery energy

n/a: flashing runs from USB power.
