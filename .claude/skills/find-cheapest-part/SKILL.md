---
name: find-cheapest-part
description: Find the cheapest in-stock LCSC part for a BOM line (value + package + tolerance + voltage, or an exact MPN), restrict to JLCPCB fee-free parts (Basic + Promotional Extended, $0 loading fee in Economic PCBA), and price a whole Altium BOM for N boards into Excel/CSV/TXT order lists with LCSC links, either from a BOM JSON or straight from the schematic Descriptions (bom_from_sch.py), using JLCPCB's public parts-search API (lcsc.com itself blocks scripts). Use when asked to source parts, pick LCSC/JLCPCB part numbers, compare component prices, build an order list, or add C-numbers to a BOM. Reference run: LEAKCAM 64-line BOM, 2026-09-15.
---

# Find the cheapest part on LCSC

## 1. The data source

lcsc.com returns 403 to scripts and its search page is JS-only. JLCPCB's parts
search hits the same warehouse and is open:

```
POST https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList
{"currentPage":1,"pageSize":50,"keyword":"10kΩ 0402","searchSource":"search","componentLibraryType":""}
```

Each hit carries `componentCode` (the LCSC C-number), `componentModelEn` (MPN),
`componentBrandEn`, `componentSpecificationEn` (package), `describe` (one-line
spec, parse value/voltage/tolerance/dielectric out of it), `stockCount`,
`minPurchaseNum` (MOQ), `componentLibraryType` (`base` = Basic, no loading fee),
`buyComponentPrices` (LCSC store tiers, USD) and `componentPrices` (JLCPCB
assembly tiers). Product page: `https://www.lcsc.com/product-detail/<C-number>.html`.
Skip hits with brand `JLCPCB Assembly` or stock 0; they are placeholders.
`noBuyReason` says "no longer manufactured" for EOL parts. Check it: the LEAKCAM
camera connector (Molex 54548-2271) was EOL and only this field said so.

## 2. Run it

```
S=~/.claude/skills/find-cheapest-part/scripts/lcsc_search.py
python3 $S --mpn TPS62823DLCR --qty 10
python3 $S --value 10k  --pkg 0402 --type R --tol 1 --qty 100
python3 $S --value 100n --pkg 0201 --type C --volt 16 --tol 10 --diel X5R,X7R,X7S,X6S --qty 300
python3 $S --value 12p  --pkg 0402 --type C --volt 50 --diel C0G,NP0 --qty 10
python3 $S --keyword "32.768kHz 12.5pF SMD3215" --qty 10        # free-text, no filter
python3 $S --bom bom.json --boards 5 --cap 100 --xlsx BOM_LCSC.xlsx --csv bom.csv --txt BOM_LCSC.txt
python3 ~/.claude/skills/find-cheapest-part/scripts/bom_from_sch.py --sheets "*.SchDoc" --boards 1 --pnp "Pick Place for X.csv" --txt BOM_LCSC.txt --xlsx BOM_LCSC.xlsx --jlc BOM_JLCPCB.csv --cart JLCPCB_parts_cart.csv   # once Descriptions hold C-numbers, regenerate all lists from the sheets
python3 $S --bom bom.json --boards 1 --min-stock 1000 --pages 4 --xlsx BOM_LCSC.xlsx --txt BOM_LCSC.txt   # the default now
```

`--min-stock N` sorts every candidate with fewer than N pieces behind the ones
with N or more, so a part a fraction of a cent dearer but with 100k in stock
beats a 5-piece remnant; lines where nothing reaches N are still priced and
get a `LOW STOCK` note (those are the ICs: K230D, Ai-M62, BQ24072, TPS61160).
`--pages 4` looks 200 hits deep instead of 100, which is where the cheap
high-stock jellybeans of popular values hide. Use both: the pure-cheapest run
for LEAKCAM put 20 lines on stocks of 1 to 55 pieces for a saving of 3 cents.

`bom.json` is the grouped BOM (one object per line: comment, footprint, part,
vrating, tol, qty, refs). The `analyze-altium-pcb` skill builds it from the
pick-and-place file plus ODB++ `PRP` attributes; that is where capacitor voltage
ratings and tolerances come from, so keep them in the schematic parameters.

## 2b. Fee-free parts for JLCPCB assembly

JLCPCB charges ~3 USD per Extended part type per assembly order. Two groups are exempt in
Economic PCBA: **Basic** (351 parts, `componentLibraryType=base`) and **Promotional Extended**
(1235 parts, `preferredComponentFlag=True` on an `expand` part). The website page
jlcpcb.com/parts/basic_parts shows both (1586). The API returns exactly that set with
`componentLibraryType:"base", preferredComponentFlag:true, searchType:2` (the flag is silently
ignored unless searchType is present). `lcsc_search.py --economic` uses it; results are labelled
Basic / Promo / Extended and fee-free parts win ties. Dump the whole list once per project
(LEAKCAM: JLCPCB_ECONOMIC_PARTS.txt) and match the Extended BOM lines against it offline; only
accept a hit with the identical footprint, the user does not want parts squeezed onto other pads.

## 3. Selection rule (what "cheapest" means here)

1. Must match package, value (±2 %), tolerance ≤ requested, voltage ≥ requested,
   dielectric in the allowed set (pF values → C0G/NP0, nF/µF → X5R/X7R/X7S/X6S).
2. Order quantity = max(needed, MOQ, first tier). If a higher tier up to `--cap`
   (default 100) gives a lower TOTAL, that tier is ordered instead. Stock must
   cover the order quantity.
3. Lowest total wins among parts with stock >= `--min-stock`; ties go to Basic
   parts, then to larger stock. Below-threshold parts come last.
4. Named parts: keyword = MPN with packaging suffixes stripped (`=P2`, `,115`,
   `(LF)(SN)`); the hit's MPN must start with it. Clone brands of jellybean
   discretes are allowed and are often 5x cheaper; the note names the original.
   For ICs the original manufacturer is what you get anyway.

Always eyeball the CSV before sending it on: a search keyword that returns the
wrong family (LEDs are the worst, use a known MPN like XL-1005UYC), a resistor
value that is not in the E-series (4R → 4.02 Ω), a voltage rating missing in
the schematic (the script assumes 16 V below 1 µF, 10 V above, and says so in
the note column), and a discontinued part with stock 0 all show up there.

## 4. Deliverable

The Excel has one row per BOM line: designators, per-board and total quantity,
value, footprint, chosen LCSC number, MPN, manufacturer, Basic/Extended, stock,
MOQ, order quantity, unit and total price, a clickable LCSC link column, the
description, the runner-up and a note. Put it in the project repo next to the
gerbers so the order list travels with the board revision.

## 5. JLCPCB assembly upload (two files, nothing else)

- `BOM_ASSEMBLY.csv`: columns Comment, Designator, Footprint, LCSC Part #; only the parts the
  machine places (hand-soldered through-hole parts removed, no-part designators absent).
- `PickPlace_<board>.csv`: `jlc_assembly_files.py "Pick Place for X.csv" --pnp PickPlace_X.csv
  --bom BOM_ASSEMBLY.csv --skip S1,S2,S3 --sheets "*.SchDoc" --odb X.tgz` writes both files from
  Altium's CSV pick-and-place (Designator, Mid X, Mid Y, Layer, Rotation in mm) and checks them
  against the sheets and the ODB++ board; parts without a C-number are left out of both, so the
  designators always match. After a same-footprint part swap in the sheets, run
  `refresh_pnp.py "Pick Place for X.csv" --sheets "*.SchDoc"` first (Comment/Description only).
  JLCPCB's part models do not always put pin 1 where the footprint does: check their placement
  preview (pink pin-1 dot vs footprint pad 1, per part) and list the parts to turn in a
  `JLC_ROTATION.csv` (designator,degrees) passed with `--rot`, so a regenerated CPL keeps them.
  LEAKCAM 2026-09-25: TPS63802 (DLA), TPS61161 (WSON-6) and DSK24 needed +180.

## 6. Fabrication zip

`build_fab_zip.py "Project Outputs for X" X.tgz LEAKCAM_gerber.zip` packs the copper, mask,
silk and paste gerbers and both drill files **exactly as Altium wrote them**. The only file
it generates is the board outline, from the ODB++ profile, because Altium's Keep-Out and
mechanical layers also carry footprint courtyards that a fab can read as internal millings.

Small round cutouts left on the outline layer (connector locating pegs are the usual case)
are **reported, not fixed**: a fab mills internal openings with a 1.0 mm bit and cannot cut a
0.6 mm circle, so they have to become non-plated pads in the footprint (pad with a hole,
Plated unticked, pad size = hole) and be re-exported. Never patch NC drill or gerber data by
hand to work around a schematic or footprint problem: the next export silently drops the
patch and the board gets built wrong. Report it and let the user fix the source.

### No V-grooves (user rule, 2026-11-20)

**Do not use V-grooves (`--vcut`), and no routed slots either (user, same day: "replace those slots also with
cheese").** Every separation is holes ("cheese"), **one drill size everywhere (1.0) and hole to hole kept**
(user: "respect hole to hole and use same drill size", "1mm holes everywhere"): boards that touch get a break line
(`--perf x=..,1.0,0.5`), a gap between boards a row along its middle (`--notch ... --cheese 1.0,0.5`), in the single
unit and in a customer panel alike. A row ending on a perf line shares its last hole with it (the joint), and the
perf line is spaced from the joints and its ends: every gap is split into equal steps >= 1.5, so no web is under
0.5 (cat-feeder: rows 16 holes, webs 0.53; line 42 holes, webs 0.52-0.61). A row's outer end keeps
`--slot-vcut-clear` (0.5) of board, at an open panel edge and at a V-cut alike.
Gap width: a 1.0 row in a 2 mm gap leaves 0.5 (1.0 at the webs) on each board; make board gaps about one hole wide
in the PcbDoc (cat-feeder: the user brings the sensor boards closer, 2026-11-20) and check the boards' fit in the
mechanics. Routed `--nc-slots` and 2.0 rows were tried the same day and dropped.
**Copper beside a break line:** spacing from joints can land a hole next to a pad. After every build run
`scripts/check_npth_copper.py BOARD.tgz FAB.zip` (exit 1 when any 1.0 hole is < 0.2 from copper; JLCPCB rule) and give
the line keep-outs, `--perf x=..,1.0,0.5,LO:HI,...`: y ranges where a hole centre would come within 0.25 of copper
(scan the line in 0.01 steps; cat-feeder 2026-11-20: 22.34:23.47, 32.40:34.89, 39.88:42.02). A keep-out's ends get
holes, a keep-out shorter than one step gets its far hole one step on, so no web drops under the set one.
The V-groove notes below are history (cat-feeder 2026-11-18). Exception: V-cuts between the copies of a panel are fine
(user 2026-11-20: "panel copies vcut is ok, it is not charged"); JLCPCB's own panelizer makes them, we ship no panel.

### Panels with V-grooves and slots (cat-feeder, 2026-11-18, history: see the rule above)

`--vcut`, `--notch`, `--grow-bottom` (and `--rails`, not for JLC orders now) add to the outline layer only.
- **No rails on the unit.** Rails only around a customer panel (never per unit inside a sheet: wasted board).
- **Only the inner V-grooves** (between the boards of one unit, straight edge to edge, marked V-CUT).
  No mouse bites (JLC delivered sole V-groove panels).
- **Slots one router width (2 mm), never wide windows** (the user fears a fab refusal): where a board is
  shorter than its neighbour, mill a 2 mm slot and leave the rest as waste on the groove so the unit stays
  rectangular. Copper >= 0.4 mm from any V-groove and from the unit's edges (JLC V-cuts between copies),
  >= 0.2 from milled slots; `--grow-bottom` adds a plain strip where an edge is too close.
- `jlc_quote.js ... --panel` takes the panelization offer in a scripted quote.
- **Correction (same day): JLCPCB's own panelizer ("Panel by JLCPCB") only V-cuts between the copies and drops
  the inner grooves** (its preview showed no line at x 23.6). With inner V-grooves, build the customer panel:
  `--repeat NX,NY --rails 5,0,0,0 --panel-place PNP.csv,BOM.csv` tiles every Gerber and drill file (header once,
  both coordinates written per copy), repeats the unit's `--vcut x=..` lines across the whole panel, adds V-cuts
  between copies and at the rail joints, rails with tooling holes + fiducials, and writes `*_panel.csv` CPL/BOM with
  designators `D_1 .. D_n`. Keep it a separate file set next to the single unit; order as "Panel by Customer".
  Check: each tiled layer equals the unit's ops shifted per copy (cat-feeder: 8 layers + 2 drill files matched).

### Separating boards inside a unit: NC slots, not outline holes (cat-feeder, 2026-11-18)

- **JLCPCB's viewer draws the board from the outer outline loop only: closed holes inside the outline
  (slots between boards) do not show** (user's preview: inner copies without slots, even with no line
  overlapping them). Do not rely on outline holes for separations.
- `--notch ... --nc-slots 2.0`: each notch becomes a **non-plated routed slot in the slot drill file**
  (Altium's route form: G00 start, M15, G01 end, M16; new NON_PLATED tool), centre line along the notch,
  **rounded ends left as routed** (user: fine, the mechanics allow for the corner lump up to r x r);
  an end on the panel's outer edge runs to the edge. The notch must be exactly DIA high.
- **No holes or slots in the V-cut area (user rule):** slot and cheese-hole edges stay `--slot-vcut-clear`
  (default 0.5 mm) from every V-cut line (inner grooves and the edges between copies); the board left there
  is a short bridge snapped by hand after the groove. Measure it on the built drill file.
- Slot ends cannot overrun into a neighbouring board when copper sits there (check with ODB++ first:
  cat-feeder had copper at 0.0 mm past both ends).
- Alternative `--cheese DIA,WEB`: a row of non-plated DIA holes along the notch, WEB of board between
  them, first/last tangent to the ends; always visible to the fab, but leaves ~DIA/2 bumps along the
  whole edge after snapping. Routed slots give clean edges: default for boards that fit into seats.
- V-cut lines are never drawn over an outline edge (`vcut_pieces`): an overlap merged slot ends into the
  groove line.

### Most economical order: single unit, break line of holes (cat-feeder, 2026-11-18, user: choose this first)

- **JLCPCB V-cuts only a "Panel by Customer" order** (user), whatever the size, and a customer panel costs
  more: cat-feeder 3 x 3 panel $10.01 per set at 90 sets vs single units $8.85 at 100 (+13 %; the panel fees
  alone $8.12 PCB + $51.50 assembly). So the default order is the **single unit, no V-cut, no rails**:
  - boards that touch inside the unit: a break line of non-plated holes ("cheese"),
    `--perf x=X:Y0:Y1,DIA,WEB` (cat-feeder: 1.0 holes, 0.5 webs, 38 holes on 65 mm). Measure copper on both sides
    of the line first (ODB++) and shift the line's centre to the side with room (cat-feeder x 23.4, 0.2 into
    the sensor strip: controller board copper from 0.65, sensor side 1.3); hole edge >= 0.2 from copper;
  - boards with a gap between them: a row of 1.0 holes (`--cheese 1.0,0.5`, joint hole on the break line, see
    "No V-grooves"); routed `--nc-slots` until 2026-11-20, now not used. Old slot note: where a slot meets a break line (no
    V-cut there) run it past the line (`--slot-perf-clear -0.2`; an end within 1 mm of a `--perf x=` line takes it,
    the other ends keep `--slot-vcut-clear`) so the web left on the line is about one hole web;
    the break line leaves out holes within 0.25 of a slot;
  - render the unit (copper, outline, holes, slots) and look before committing.
- **No own customer panel** (user 2026-11-20: "remove panelization custom", "it was more expensive at the end", "i can
  panelize in UI"): ship the single unit only; for larger orders the user panelizes it in JLCPCB's order page ("Panel
  by JLCPCB"), which V-cuts between the copies at no charge, and every separation inside the unit is holes, so its
  dropping of inner grooves no longer matters. `--repeat` / `--panel-place` stay in the script but are not used.
