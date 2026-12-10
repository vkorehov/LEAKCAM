---
name: analyze-altium-pcb
description: Review an Altium PCB layout (placement, layer stack usage, power-net trace widths against IPC-2221, planes/pours, via counts, decoupling per BGA ball, edge clearance, diff pairs, keep-outs) on a Linux box with no Altium. Prefer the project's ODB++ export (Project Outputs for <project>/<board>.tgz) over parsing the binary .PcbDoc. Use when asked to look at, review or audit a PCB layout, routing, stackup or placement delivered as .PcbDoc, or to check whether a trace is wide enough for its current. Companion to `review-altium-schematic`. Reference run: LEAKCAM MIFA.PcbDoc (K230D + BL616, 6-layer JLC06161H-3313), 2026-09-11.
---

# Review an Altium PCB without Altium

## 0. Use the ODB++ export first

Altium projects that have been run through Fabrication Outputs carry an ODB++
archive at `Project Outputs for <project>/<board>.tgz` (LEAKCAM: `Project Outputs
for LEAKCAM/MIFA.tgz`). It is plain text, fully documented, and contains what the
binary .PcbDoc parser cannot recover reliably: pour/plane outlines (S records),
component pins with nets, a net-to-feature map, drill nets and the board profile.
Use it whenever it exists and is newer than the .PcbDoc; fall back to section 1
only when there is no export.

```
S=~/.claude/skills/analyze-altium-pcb/scripts/odbpp.py
python3 $S "BOARD.tgz"                              # outline, unplaced parts, copper per layer incl. every pour with its net and area, drill sizes
python3 $S "BOARD.tgz" --check                      # ALWAYS first: line ends on vias must carry the via net (validates the FID mapping)
python3 $S "BOARD.tgz" --power VBAT 0V8 1V1 3V3     # per rail: width x length per layer, IPC-2221 current, pour area, via count
python3 $S "BOARD.tgz" --decouple U3                # every power ball of U3 -> nearest same-net capacitor pin (mm)
python3 $S "BOARD.tgz" --near U5 3.5                # what sits around a regulator (input cap must be closest, same side)
python3 $S "BOARD.tgz" --edge 0.3                   # outer copper within 0.3 mm of the outline; negative = over the edge
python3 $S "BOARD.tgz" --pairs                      # *_P/*_N pairs: length per layer, skew, layer splits
```

Format notes and traps are in the script docstring (CRLF everywhere; symbol
sizes in microns; `FID C|H layer feature`; feature index is 0-based over L/P/A/S
records; physical layer order comes from `matrix/matrix`, not from eda/data).
For anything the flags do not cover, `from odbpp import Odb` and query
`o.comps`, `o.feat[layer]`, `o.nets`, `o.fid` directly: a 30-line script answers
"which nets run on the bottom layer and how long" or "which parts sit under the
module" faster than reading Altium screenshots.

## 1. Fallback: parse the .PcbDoc

```
python3 ~/.claude/skills/analyze-altium-pcb/scripts/altium_pcb.py BOARD.PcbDoc
python3 ~/.claude/skills/analyze-altium-pcb/scripts/altium_pcb.py BOARD.PcbDoc --layers
python3 ~/.claude/skills/analyze-altium-pcb/scripts/altium_pcb.py BOARD.PcbDoc --power VBAT 0V8 1V1 3V3
python3 ~/.claude/skills/analyze-altium-pcb/scripts/altium_pcb.py BOARD.PcbDoc --net GND
python3 ~/.claude/skills/analyze-altium-pcb/scripts/altium_pcb.py BOARD.PcbDoc --near U3 500
```

Needs `7z`. The binary record layouts and the traps in them are documented in the
script's docstring; read it before changing the parser. The ones that bite:
coordinates are 1/10000 mil, layer 32 is the bottom (a 6-layer board uses
1,2,3,4,5,32 not 1..6), and every Pads6 record has a 4-byte trailer after its
payload without which the parser stops at the first pad.

Sanity-check before trusting a run: the component count should match the
schematic BOM, net 65535 means unrouted, and the board outline should be a
plausible size. If the outline parse fails, fall back to the component extent.
The .PcbDoc parser does not read polygon pours, so a rail that "has no copper"
on an inner layer may simply be a plane; confirm with the ODB++ export.

## 2. What the numbers mean

**Trace current, IPC-2221** `I = k · dT^0.44 · A^0.725` with A in mil², k = 0.048
external, 0.024 internal. The script prints this per width. Copper thickness comes
from the stackup, not from assumption: JLCPCB 6-layer is 1 oz (1.378 mil) outer
and **0.5 oz (0.5984 mil) inner**, so an inner-layer trace carries roughly a third
of the same width on an outer layer. A 20 mil inner trace is good for about 0.4 A.

**Vias** A 0.3 mm plated via carries roughly 0.5 to 1 A for a 10 to 20 °C rise.
Power nets crossing layers need a group, not one via. Count them with `--power`.
Switch nodes of regulators whose inductor sits on the other face (`NetL*` nets
between a `U` SW pin and an `L` pin) are the usual single-via offenders.

**Decoupling** `--decouple` gives ball-to-cap-pin distance. Under 0.7 mm means the
cap is directly behind the ball on the far side (via-in-pad or dog-bone); over
3 mm on a core rail is a finding. Unplaced caps are excluded automatically.

**Placement completeness** Components parked outside the board outline are not
placed yet. The script lists them; a review of "the layout" that ignores 180
unplaced parts is worthless, so say what fraction is actually done.

## 3a. Footprints first: positions AND sizes, from the real files

Net names per pad matching the schematic, and a clean Altium rule check, prove nothing about the footprint itself.
Before the checklist below, on every review:

- **Handedness:** `electronics/tools/pcb_pin_check.py BOARD.PcbDoc [DESIGNATOR ...]` (cat-feeder repo; works on any
  board with its *.PcbLib beside it) compares each component's pad positions with its library footprint and prints pin
  tables to hold against the datasheet's top view. Catches parts mirrored with X/Y while dragging (cat feeder
  2026-11-15: U1, U5, USBC1 mirrored through several reviews). Never judge handedness from pads on one line.
- **Pad sizes:** `electronics/tools/pcblib_pad_sizes.py` (run in the folder with the *.PcbLib and easyeda/*.json;
  `--fix` repairs) compares generated footprints' pad sizes with their EasyEDA source. Then confirm in the EXPORT, not
  in the source data: the pad's symbol in ODB++ `layers/top_layer/features` (`$n r350` = a 0.35 mm round dot,
  `rect350x1300`, `oval...`) for at least every IC and every non-square pad, against the datasheet land pattern.
  Cat feeder 2026-11-16: the EasyEDA converter wrote the size fields in the wrong order and the DRV8833's 0.35 x 1.3 mm
  lead pads were 0.35 mm dots in 8 libraries, unnoticed until manufacturing prep; the user saw the 3D model's leads
  run past the pads.
- **Pad record layout** (Pads6 in a .PcbDoc, pad primitive in a .PcbLib, fifth subrecord): x, y at 13 and 17; then
  x size, y size for the top layer at 21 and 25, the middle at 29 and 33, the bottom at 37 and 41 (interleaved, NOT
  x, x, x, y, y, y); hole at 45; shapes top/mid/bottom at 49-51 (1 round or oval, 2 rectangle); rotation double at 52.
  Altium rewrites all three layers to the top values when it saves a simple pad.
- **When the user says a footprint or model looks wrong:** measure the library file and the export before answering.
  Arguing from the source data (EasyEDA JSON, datasheet) defends what was intended, not what is in the file.
- **3D model with EVERY new .PcbLib (user rule, 2026-11-17):** whenever a footprint library is made or replaced
  (easyeda_to_altium.py, a part swap), download its EasyEDA STEP in the same step: the package's SVGNODE `attrs.uuid`
  -> `https://modules.lceda.cn/qAxj6KHrDKw4blvCG8QJPs7Y/<uuid>` -> `models/<footprint>.step` (LFS; check it starts
  `ISO-10303-21` and is in millimetres), and give the user the placement: model centre from the footprint origin
  (`c_origin` minus the package `head` x/y, 10 mil units, EasyEDA y points down), `z`, `c_rotation`. Also audit the
  project's PcbLibs: every one without `Library/Models/<n>` (7z l) needs its STEP. A library without a model is unfinished.
- **3D bodies:** do not embed STEP models into a .PcbLib from Linux (tried 2026-11-16: libraries read back fine here,
  the PCB editor crashed after Update From PCB Libraries; Altium's model checksum is unknown). Download the STEP files
  and let the user attach them (Place > 3D Body, Generic, Embed Model). A 3D model whose leads miss the pads is a
  finding about the pads, not about the model.

## 3. Checklist, in the order things go wrong

Stackup and layer intent
- Ask what each copper layer is for before judging anything, then check the
  routing matches: a layer meant to be a solid plane must have no tracks on it.
- Reference continuity: every routed layer needs an adjacent solid plane. On a
  6-layer 1.6 mm JLC stack the thin dielectrics are L1-L2, L3-L4 and L5-L6
  (0.1 mm); the two cores are 0.55 mm. Put the ground planes on the thin side of
  the layers that carry signals.
- Signals on a layer whose nearest plane is a chopped-up power layer have a
  broken return path. Flag it.

Power
- Every rail: peak current from the schematic against the narrowest segment.
- The input rail (battery, adapter) carries the sum of all regulator inputs, not
  the largest one. This is the usual miss.
- Switcher loops: input capacitor to VIN pad, and SW node area. Use `--near` on
  each regulator and check the input cap is the closest part.
- Feedback nodes and enable/power-good traces away from SW nodes and inductors.

Placement
- Antenna: distance to every board edge, ground clearance, and what sits under
  it on every layer including connectors on the far side.
- Crystals: distance to their IC, and never routed through an inner layer.
- Connectors and the SoC: check thermal path and mechanical clearance.
- Parts on the far side of a plane layer cut that plane; list them.

High speed
- Differential pairs (USB, MIPI, Ethernet) on which layer, against which
  reference, and whether both halves are on the same layer.
- Count layer changes on a pair; each via pair needs a ground via beside it.

Manufacturing
- Via and hole sizes: list the distinct sizes. Mixed drills cost money; the
  fab's cheap tier usually wants one size (JLCPCB: 0.3 mm hole / 0.5 mm pad).
  Thermal-pad vias of small regulators are often left at a library default of
  0.2 mm; check the `--power`/drill summary for stray sizes and where they are.
- Copper to board edge: `--edge 0.3`. Anything negative is over the outline and
  will be milled; long sense traces along an edge are also a moisture path.
- Through-hole pads for soldered wires need a hole, not a surface pad.

Layer plan drift
- Compare the pours the export actually shows per layer with the documented
  plan (LEAKCAM: LAYERS.txt). Designers move pours between inner layers while
  routing; either the board or the document has to change before fab.

## 4. Report

Lead with how complete the layout actually is, then blockers (a rail that cannot
carry its current, a plane that is not a plane), then signal integrity, then
manufacturing. Give the current numbers, not adjectives. Offer to re-run after
changes; the script makes a diff cheap.

## Docs stay true (user rule, 2026-11-18)

Any wrong, stale or unclear statement met in a README, TODO, doc or code comment (pin maps, positions, sizes,
versions) is checked against the source (netlist, ODB++, STEP, code) and fixed at once in the same session; never only
reported. Example: a README had the Hall sensor on IO29 and the beeper on IO11; the netlist says IO11 (HALL_IN) and
GPIO22 (BUZZ).
