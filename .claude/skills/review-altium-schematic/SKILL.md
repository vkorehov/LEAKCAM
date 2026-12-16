---
name: review-altium-schematic
description: Review an Altium .SchDoc schematic (power tree, power-up sequence, IO voltage domains, standby leaks, missing mandatory parts) on a Linux box with no Altium, by reconstructing the netlist from the binary file and comparing against the chip vendor's hardware design guide and reference boards. Use when asked to review, check or audit a schematic / power sequence / PCB design delivered as .SchDoc or .PrjPcb, or when a hardware repo is cloned for review. Reference run: LEAKCAM (K230D + BL616 + TPS63802/TPS62823 + BQ24072), 2026-09-07.
---

# Review an Altium schematic without Altium

## 1. Get a netlist you can trust

```
python3 ~/.claude/skills/review-altium-schematic/scripts/altium_sch_netlist.py FILE.SchDoc            # components, nets, unconnected pins
python3 ~/.claude/skills/review-altium-schematic/scripts/altium_sch_netlist.py FILE.SchDoc U3 U7      # per-pin report for designators
python3 ~/.claude/skills/review-altium-schematic/scripts/altium_sch_netlist.py FILE.SchDoc --net 1V8  # pins on nets matching a name
```

Needs `7z` (present) or python `olefile`. Multi-sheet projects: run once per .SchDoc; sheet
ports (RECORD=18) are not merged across sheets, so join them by name yourself.

Before believing "UNCONNECTED", sanity-check the parser on that file:
- a few pins you know are wired must show their net (e.g. a regulator's VIN);
- the unconnected count per big IC should be plausible (NC balls, unused IO), not "every VSS";
- if a whole family of pins (all VSS, all VDD) shows unconnected, print their `end`
  coordinates and the nearest wire (see the script docstring). In LEAKCAM this proved
  the K230D power balls were really unwired: nearest wires were other pins' traces.

Parser pitfalls already handled (do not re-debug): mixed-case keys, OwnerIndex offset by the
header record, PartCount stored as parts+1, pin rotation in PinConglomerate bits 0-1,
`*_FRAC` coordinates, T-junctions without junction records, labels mid-wire, pin-on-pin joins.

## 1b. Editing a .SchDoc from Linux

Two tools, both in `~/.claude/skills/analyze-altium-pcb/scripts/`:
- Same-length edits (swap one Comment text for another of equal length, change a
  rule limit): patch the bytes in the raw file; the FileHeader stream is stored
  contiguously right after the 512-byte header, verify with `raw.find(stream)`.
- Anything that changes a record's length (new Description text, added
  parameter): rebuild the FileHeader stream (records are `u32 len|type<<24` +
  pipe-delimited text) and write it back with `cfb_rewrite.rewrite(src,
  {'FileHeader': data}, dst)`, which re-serialises the compound file keeping the
  directory tree. Verified round-trip on all LEAKCAM sheets and MIFA.PcbDoc.
Record facts: `OwnerIndex` of a designator/parameter record + 1 = index of its
component record in the stream (record 0 is the header). The component's
Description is `|ComponentDescription=...|` in the RECORD=1 record; the BOM
Comment is the RECORD=41 parameter with `Name=Comment`.
Tell the user to close the sheet in Altium before pulling; binaries do not merge.

## 2. Gather the references first, then review

- Chip vendor hardware design guide: power rails table (voltages, currents, "recommended LDO"),
  the power-up ORDER sentences, "must be powered / can be left unpowered" per rail, boot pins,
  reset, crystal, DDR calibration resistors. Quote it, do not paraphrase from memory.
- At least one shipping reference board schematic (EVB + a production board such as a "Zero").
  Extract its power tree, EN/PG chain, pull-up rails and what it leaves unconnected. Where the
  guide says "recommended" and a production board does otherwise, the board wins.
- Every regulator datasheet: Vfb, divider limits (R2 max), Cff rule, EN threshold and VIH,
  PG polarity and behaviour when EN=low, active discharge yes/no, soft-start and PG delays,
  min Vin. `pdftotext -layout` + grep is enough.
- Every module datasheet: IO voltage (tracks VDDIO?), which pins are firmware-defined GPIO
  versus fixed function, pins that must float (e.g. BL616 module VDD11), EN polarity.

Save every PDF you fetch next to the project (the user asked for `~/k230d-hw/` in the
reference run) and name the source in the report.

## 3. Checklist, in order of how often it bites

Power tree
- Every power ball of every IC on a net. List per rail: which balls, which regulator.
- Rail voltage vs the ball's spec (0.9 V on a 0.72-0.88 V core is a fail).
- Divider arithmetic for every adjustable regulator; R2 within the datasheet limit; Cff.
- Switch current limit at OUR operating point: compute the duty (boost D = 1 - Vin x eff / Vout at the lowest
  input) and the peak current at the worst load, then read the limit's test conditions. A headline "4 A" at
  VIN 5 V / 50 % duty with no minimum is not a rating (cat-feeder MT3608, bug-001: ~1.4 A at a low cell, 60-75 %
  duty). Prefer a part that guarantees a minimum at our VIN (TLV61048: 2.9 A min at 3.3 V); a cheap part with only a
  typical figure needs a bench test at the lowest input before the layout.
- Output/input capacitance vs datasheet table; one 22 uF on an SoC core rail is thin.
- Rails the guide marks "must be powered" (PLL analog, DDR VREF/ZQ) even if the block is unused.
- Unused IO banks left unpowered only if the guide allows it; note which GPIOs die with them.

Sequence
- Draw the chain: what drives each EN, what each PG feeds, what each pull-up references.
- Check the vendor's order sentences one by one against the chain, including analog rails
  fed through beads (they inherit their source rail's position).
- EN logic: source high level >= regulator VIH (TPS63802 VIH 1.2 V; a 0.8 V rail cannot enable it).
- Pull-down on the first EN so all rails are off while the PMU output is undefined.
- Power-down: which regulators have active discharge, which rails linger, does reset assert first.
- Compute the timeline from datasheet soft-start/PG delays; reset release must be after it.

IO voltage domains
- For every signal crossing chips: driver domain voltage vs receiver bank voltage and abs max.
  Typical fails: 3.3 V module GPIO into a 1.8 V PMU/RTC pin; SDIO to a module at a different VDDIO.
- Establish which domain a pin is in from the reference board's SYMBOL, not from GPIO numbering.
  K230: GPIO0/BOOT0, GPIO1/BOOT1, RSTN, TEST_EN, INT*, OUT* are in the 1.8 V SYSTEM domain
  (Zero symbol block "VDDIO: 1V8"); BANK0 starts at GPIO2. I wrongly flagged 1.8 V boot pull-ups
  as a 3.3 V-bank violation once; render the reference page to PNG (pdftoppm) and look.
- Two pull-ups on one net to different rails.
- Which supply actually powers a pin group (K230: MMC0 and MMC1 both hang on VDD3P3_SD, not a bank).

Standby / battery
- Every resistor from an always-on rail: where does its current go when the rest is off?
  A pull-up from the always-on rail into a pad of an unpowered chip back-powers it through the
  ESD diode (LEAKCAM: 10 k from 1V8_RTC into an unpowered BL616 ~ 120 uA).
- PG pull-ups referenced to a rail that is high in standby waste current while PG is low.
- Wake sources must be powered in standby; a BLE module on a switched rail cannot wake anything.
- Cold-start behaviour of the PMU (which INT pins work before software config).

Mandatory parts that are easy to forget
- Crystals (24 MHz main, 32.768 kHz RTC if timer wake is used), load caps.
- DDR calibration resistors (ZQ/ZN 240 R), VREF divider, DDR power on the same net as the SoC.
- Reset network, boot-mode pins at the right level for the intended medium, TEST_EN tied.
- Analog PHY reference resistor (MIPI_REXT 200 R), PHY test pins left floating (MIPI_ATB).
- Decoupling per power ball group (compare count with the EVB).

Chargers / USB-C
- Power-path: system rail on OUT, cell on BAT; ILIM and ISET arithmetic with the datasheet K values.
- USB-C sink with 5.1 k CC pull-downs may only draw 500-900 mA from a default source; an ILIM
  above that needs Rp detection or a source that advertises more.
- TS network matches the datasheet NTC assumption; safety timer value.

Housekeeping
- One wire-to-board connector family and pitch on a board, all or nothing (user, cat feeder 2026-11-17): a single
  header in another pitch means a second cable type, crimp tool and plug stock for the user and the kit. When one
  connector seems to need something else (e.g. the battery's current above a 1.25 mm contact's 1 A), weigh moving
  ALL of them; the user accepted 1.25 mm for short motor peaks. Buy motors/cells with that plug fitted.
- Un-annotated designators (`R?`, `A*`) and duplicate designators.
- Connector pinout vs the mating part's datasheet (camera FPC, SD socket).
- Net names that lie (e.g. `VBAT` on the charger OUT pin).

## 3b. Then verify the sequence dynamically

A clean netlist does not prove the board powers up, down and back up correctly. Finish every
review with the `verify-power-sequence` skill: simulate cold start, power-down decay, restart after
a gap and back-feed into switched rails, and compile-check PoC firmware for the power-owning MCU.
LEAKCAM (2026-09-23): asymmetric regulator discharge and pull-ups to a switched rail both passed
this checklist and only showed up in that step.

## 4. Report

Lead with blockers (chip cannot start / will be damaged), then sequencing, then domains, then
standby, then minor. One line per finding: net or designator, what is wrong, what to change,
which source says so. Say explicitly what was verified by netlist versus inferred from the
reference board. Offer to re-run after the fix; the netlist script makes a diff cheap.

## Connector mating check (LEAKCAM bug-005, 2026-10-24)

Matching pin numbers is not enough. For every board-to-cable connector, trace each conductor from the far end
(camera, module, plug) through the cable (which side its contacts face at each end) and the connector's contact
type (top / bottom / double, from the maker's drawing, e.g. Hanyones "L" = low/bottom contact) to the pad, and
compare with the reference board's exact part. LEAKCAM: J4/J5 05B20L22P is bottom contact, the BPI board's
AFC07-S22ECA-00 top contact, identical footprints: the Pi Zero cable then lands camera 3V3 on GND. When a part is
replaced (discontinued, sourcing), check the contact side against the reference board, not against the old part.

## Docs stay true (user rule, 2026-11-18)

Any wrong, stale or unclear statement met in a README, TODO, doc or code comment (pin maps, positions, sizes,
versions) is checked against the source (netlist, ODB++, STEP, code) and fixed at once in the same session; never only
reported. Example: a README had the Hall sensor on IO29 and the beeper on IO11; the netlist says IO11 (HALL_IN) and
GPIO22 (BUZZ).
