---
name: edit-altium-schematic
description: Change component fields in Altium .SchDoc sheets from Linux without Altium - BOM Comment, Description, any parameter (add or update), in one sheet or across a whole project from a designator->value CSV - by rewriting the binary records and re-serialising the compound file. Use when asked to unify BOM comments, put LCSC/supplier numbers into components, rename values, or bulk-edit schematic parameters. Companion to `review-altium-schematic` (read/verify) and `find-cheapest-part` (produces the designator->LCSC map). Reference run: LEAKCAM, 219 components across 8 sheets, 2026-09-15.
---

# Edit an Altium schematic without Altium

## 1. Commands

```
E=~/.claude/skills/edit-altium-schematic/scripts/altium_sch_edit.py
python3 $E SHEET.SchDoc --show C96                                   # component fields + parameters
python3 $E SHEET.SchDoc --set-comment C96 "10uF GRM188R61A106ME69D" --dry-run
python3 $E SHEET.SchDoc --set-description C96 "C5137565"
python3 $E SHEET.SchDoc --set-param C96 LCSC "C5137565"              # updates, or appends a hidden parameter
python3 $E "*.SchDoc" --map map.csv --field description               # csv rows: designator,value
python3 $E "*.SchDoc" --map map.csv --field param:LCSC
python3 $E "*.SchDoc" --map map.csv --field comment
```

Writes in place (or `--out`). A glob applies the map to every sheet; designators
that are not on a sheet are skipped, so one CSV serves the whole project.

## 2. Rules learned the hard way

- **Close the sheet in Altium first** and have the user pull afterwards. Git cannot
  merge these binaries; a concurrent Altium save loses one side.
- **Set both copies of a text.** When a Description or Comment ever contained a
  non-ASCII character (Ω, µ, °), Altium stores `%UTF8%ComponentDescription` /
  `%UTF8%Text` next to the ASCII field and displays the UTF8 copy. The script sets
  both; if you patch by hand, do the same or the change is invisible in Altium.
- **Lengths may change freely.** Records are re-serialised and the compound file
  is rebuilt by `cfb_rewrite.py`; round trips are byte-identical. Do not try to
  keep lengths equal by trimming other parameters, that was a bad detour.
- **OwnerIndex + 1** is the owner's record index (record 0 is the header).
- **New parameters are appended** at the end of the stream with the header
  `Weight` incremented. Altium attaches children by OwnerIndex, so position does
  not matter for loading; still, open one edited sheet in Altium before relying
  on appended parameters in a release.
- **A part swap that brings a new footprint library also brings its 3D model** (user rule, 2026-11-17): download
  the EasyEDA STEP to `models/<footprint>.step` at once and give the user its placement (skill analyze-altium-pcb,
  section 3a, "3D model with EVERY new .PcbLib"); the user attaches it in Altium (embedding from Linux crashes Altium).
- **Verify after writing**: run `review-altium-schematic`'s netlist script on the
  sheet (it must still list every component with its pins) and `--show` the
  edited designator. The script itself re-reads the file and checks the record
  count.
- Unifying BOM lines means the Comment strings must be identical byte for byte;
  "1uF 1206 50V" and "1uF 50V 1206" are two BOM lines. Pick the wording that
  matches the majority and change the outliers.

## 3. Typical flows

- **LCSC numbers into the schematic**: run `find-cheapest-part` on the BOM, export
  `designator,code` from its CSV (`refs` column split on spaces), then
  `--map map.csv --field description` (JLCPCB's BOM tool reads a column that
  holds the bare C-number) or `--field param:LCSC` to keep the Description.
- **Merge duplicate BOM lines**: find lines whose value/package/rating match but
  whose Comment text differs, `--set-comment` the outliers, re-export the BOM.
- **Value changes** (510k -> 511k to share a reel): same `--set-comment`; note
  the engineering reason in the commit, the tool does not judge it.

Scripts: `scripts/altium_sch_edit.py`, `~/.claude/skills/find-cheapest-part/scripts/refresh_pnp.py` (re-syncs the Comment/Description columns of Altium's pick-and-place CSV after sheet edits), `scripts/cfb_rewrite.py` (compound-file
writer, also used to patch .PcbDoc streams of changed length).

## Docs stay true (user rule, 2026-11-18)

Any wrong, stale or unclear statement met in a README, TODO, doc or code comment (pin maps, positions, sizes,
versions) is checked against the source (netlist, ODB++, STEP, code) and fixed at once in the same session; never only
reported. Example: a README had the Hall sensor on IO29 and the beeper on IO11; the netlist says IO11 (HALL_IN) and
GPIO22 (BUZZ).
