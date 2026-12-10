---
name: cr10-abs-printing
description: Print ABS on the user's enclosed CR-10 - the presets to pick (filament ABS CR-10 + process 0.20mm ABS parts @CR-10), why ABS differs from PETG here (warp lifts corners, tree supports pop off the glass, the nozzle knocks curled edges), the G-code checks before upload and what to do when an ABS print fails. Use whenever a part is sliced or printed in ABS, the user switches the filament to ABS, or an ABS print warps, lifts or loses its supports. Printer, OctoPrint and slicing steps: skill cr10-printing; slicer keys: skill orca-slicer-config.
---

# ABS on the CR-10

The printer is enclosed. The hot end allows 240 °C max (PTFE-lined heat break, skill cr10-printing).

## Proven settings (user, 2026-11-13: "print is good, remember these settings")

The presets below, exactly as saved, gave the first good ABS print (dollhouse lift cabin print 1, 11 h, 73.9 g, flat
parts, no supports). **Do not change them for a new ABS print without the user asking.** As read from Orca that day:
nozzle 240 / 240, bed 100 first layer then 95, door closed, glue; fan off 3 layers then 40-50 % on every layer,
overhangs 60 %; retraction 0.8 mm (0.6 since 2026-11-23, user, after a clog), restart extra 0, z-hop 0.4 Normal Lift, no wipe; walls/top 20, infill 30, first
layer 20 mm/s; 0.2 mm layers, 3 walls, 20 % infill; brim outer 5 mm, no raft; scarf seam (external), aligned; layer
slowdown off; max flow 7 mm3/s. Left over: a bit of fine stringing, accepted as normal for ABS at this retraction
(more retraction, 1.2 + 0.2, made it worse on 2026-11-06); pulls off by hand or with a quick pass of hot air.

## Presets (2026-10-31)

Pick **both**; the PETG process preset has no raft and must stay that way.

| Preset | Key | Value | Why |
|---|---|---|---|
| filament `ABS CR-10` | `nozzle_temperature` / initial | 240 / 240 °C (230 is an option again at PETG speeds) | the physics gate (ABS at 230 °C melts only ~3.6 mm³/s) only matters for 1.5x+ speeds; the old Simplify3D profile ran 240 at 40 mm/s walls |
| | `hot_plate_temp` / initial (all plate types) | **95 / 100 °C (first layer 100, the rest 95), enclosure door CLOSED** (user 2026-11-06, after first choosing 100 on all layers; back from 105: the bottom 5-10 mm of the 1.8x treads came out wavy, then the edges evened out - ABS softens at ~100-105 °C, so near a 105 °C bed the walls stay soft for hours; the old S3D profile ran 100). 105 was set 2026-11-01 | the most the bed does with margin: door closed it holds 100 °C at ~68 % power and crept to 106 °C at 81 % (autotune 2026-11-01); door OPEN it gains only ~2 °C/min near 95 °C and stalls below 100. Firmware: heating watch 180 s per +2 °C (ac1099e), autotune cycle 60 min (9ba596d). Never ABS with the door open |
| | `fan_min_speed` / `fan_max_speed`, `fan_cooling_layer_time` | **40 / 50 %, on every layer** (`fan_cooling_layer_time` 9999 s), first 3 layers off (user 2026-11-06) | at PETG speeds a 5-tread layer takes ~3.5 min, so the old "layers under 45 s" rule never switched the fan on; the old S3D profile ran 20-30 % on every layer. Was 20/40 % on short layers (2026-11-04), 0 before |
| | `overhang_fan_speed`, `enable_overhang_bridge_fan` | 60 %, on (user 2026-11-06; 40 % from 2026-11-04) | not below the layer fan |
| | movement: retraction **0.8 mm, restart extra 0** (user 2026-11-06, same as PETG; the 1.2 + 0.2 of the 1.8x treads left a mass of strings in the slot), no wipe, z-hop 0.4 Normal Lift (back 2026-11-04 after a knocked part; PETG has 0), seam aligned, no wipe on loops (2026-11-04) | | = the working PETG values. The 2026-11-02 "fixes" (retraction 1.2, wipe 1.5, spiral z-hop 0.4, seam back, wipe on loops) did not fix the edges and were removed (user). Re-add changes ONE at a time, with a print each, to see what each does |
| | `filament_max_volumetric_speed` | 7 mm³/s | |
| process `0.20mm ABS parts @CR-10` | copy of `0.20mm enclosure parts @CR-10` + brim outer_only 5 mm, `raft_layers` 0 (was 3 until 2026-11-01) | | brim always, see below |
| | speeds: **the PETG speeds** - walls/top/gap/bridge 20, infill 30, support 25/20 mm/s, first layer 20/30 (user 2026-11-06, confirmed 2026-11-12: proven, keep; 1.2x tried and reverted the same day) | | 1.8x (walls 36, infill 54) fixed nothing and made the surface worse: infill print-through on long walls, ringing after holes. Faster speeds are not a fix for ABS here |

**Brim always (user rule, 2026-11-01): ABS never prints bare, and a brim beats a raft even with supports outside
the part.** The process preset has `brim_type` outer_only, `brim_width` 5, `raft_layers` 0 (Orca draws no brim when a
raft is on). Organic tree supports never get a brim on their feet (skill cr10-printing): when supports must stand on
the bed outside the part, pick a support style whose base gets the brim (normal supports) or re-orient so none are
needed. A raft only if the user asks for one.

Edit order (skill orca-slicer-config): filament first, then the process preset. Selecting a preset discards unsaved
edits in every group, so `save_preset` before switching.

**Overhangs always supported (user rule, 2026-11-22: "always add support for those"):** any ceiling over air
(a pocket open towards the bed, a step, a ledge) gets support, per object: `set_object_config` enable_support 1,
support_type normal(auto), support_on_build_plate_only 1, threshold 45. Check the slice stats for
`internal_bridge`/`bridge`/`overhang_perimeter` over a cavity and the `render_plate(view="preview", angle="bottom")`
picture; normal supports (not organic trees: their feet get no brim). First case: the idler holder's 625 pocket on the
bed face (16 -> 11 mm ring ceiling).

## Why (the 2026-10-31 failure)

Two zenja clamps, flat, ABS with the PETG process preset: organic tree supports 18 mm tall (layers 1-90) beside the
part ends, standing on the bed. ABS shrank, the part ends lifted, the trees' small feet (organic trees never get a
brim) broke off the glass, and the nozzle (z-hop 0) knocked them over. The same setup printed fine in PETG.

## Before upload

Check the saved G-code (cr10-printing section 2):

- `; filament_settings_id = "ABS CR-10"`, `; print_settings_id = 0.20mm ABS parts @CR-10`; raft or brim per the rule above;
- `M140 S105` / `M190 S105`, `M109 S240`;
- only `M106 S0` / `M107` (no fan on);
- a brim on layer 1 (`; FEATURE: Brim`), and around any support feet on the bed;
- grams: ABS 1.04 g/cm³ (about 0.82 x the PETG grams of the same plate).

Ask whether the bed is clear and glued (ABS needs glue on the glass) and the enclosure door closed before starting.
Never start or restart a print without the user's go for that print (2026-11-01: the user stopped one started on an inferred yes).

## If it still fails

- Corners lift: brim on the part (already in the preset); a hotter bed needs the user first (110 is unreachable, see the table).
- Trees still fall: fewer/no supports by orientation, or `support_style` with a real base (normal supports) instead
  of organic trees.
- Wavy, lumpy walls only in the bottom 5-10 mm, even higher up: bed heat (ABS softens at ~100-105 °C). Bed 100 on the
  first layer, 95 after (user 2026-11-06). Not the first layer (only ~0.6 mm).
- Vertical streaks at infill spacing on long walls: infill print-through. Slower speeds (PETG speeds), then 4 walls.
- Echoes right after holes and corners: ringing from speed; walls at 20 mm/s.
- Speed is not a fix for ABS here: 1.8x (2026-11-04) did not help the seam (the scarf seam did) and made the surface worse.
- Layer splits on tall parts: enclosure too cold; let the bed heat the chamber 10-15 min before starting.
- Record every outcome in this file's failure log below.

## Failure log

- 2026-10-31 zenja x2 flat, PETG process + ABS filament: supports popped off the bed (above). Fixed by the presets above;
  `zenja_x2_flat_abs_raft.gcode` (12 h 39 min, 60.7 g) sliced, result pending.
- 2026-11-01 dollhouse brackets (4 eave + 2 ridge, standing on their 20 mm profile, no supports): bed 110, 5 mm brim,
  no raft; "fast" = 2x the preset speeds per object (walls 40, infill 60, solid/top 40; the user cut 2.5x to 2x);
  `majina_brackets_abs_brim_2x.gcode` (3 h 31 min, 26.5 g): stopped while heating, before homing, with "Heating failed,
  system stopped! Heater_ID: bed" (bed stalled at about 98-100 °C, target 110). OctoPrint went to "Offline after error";
  a connect cleared it. Re-sliced with bed 100 as `majina_brackets_abs_bed100_2x.gcode` (3 h 31 min, 26.5 g).
  2026-11-01: failed again before homing: bed full power (B@:127) for 60 s, bed stayed at 26.7 °C -> no heater current
  (thermistor fine). Hardware fault in the bed heater circuit (bed connector/wires/terminal/MOSFET; the 98 °C stall
  before was likely the start of it). The user found the heater working; the enclosure had been open. A bed autotune
  (M303 E-1 S100 C4) then also stopped at ~92 °C with the door open (~2.4 °C/min there). Fix: the watch period
  60 -> 180 s (firmware flashed 2026-11-01, EEPROM kept) and the door closed for ABS.
  Bed PID re-tuned at 100 °C with the door closed (217.48 / 42.78 / 737.03, saved). The bed reached and held 100 fine closed.
  `majina_brackets_abs_bed100_2x.gcode` started 2026-11-01 ~16:35, cancelled by the user while heating: brackets no longer needed (house redesigned).
- 2026-11-01 dollhouse roof connector (long roof leg side), lying on its leg face, bed 105, brim 5, no raft, 2x speeds per object:
  shortened to 182 mm (user): `majina_roof_connector_long_182_abs.gcode` (5 h 15 min, 46.8 g) sliced, never printed. 2026-11-02 the user asked for the proven speeds instead of 2x: re-sliced with the preset speeds (walls 20, infill 30, top 20; object overrides only no support, brim outer 5, raft 0) as `majina_roof_connector_long_182_abs_1x.gcode` (7 h 18 min, 47.0 g), started 2026-11-02: mostly decent (user), but (photo) fine strings across the part, a lumpy column of blobs on the end-face corners (seam / start-stop points pile up on the sharp corners), rough craters at the tops of the angled screw holes (unsupported overhang, no fan). Flat faces and layers good, no warp or lift. User approved ABS retraction 0.8 -> 1.2 mm only (filament preset; PETG keeps 0.8); then ("change whatever is needed for ABS"): wipe 1.5 mm, spiral z-hop (0.4 kept: warp guard), seam back + wipe on loops, all ABS presets only. Next ABS print shows whether it helped.
- 2026-11-02 dollhouse stair treads x5 (of 8), standing on the profile end (all walls vertical, no supports, screw holes
  horizontal), first print with the new ABS settings (retraction 1.2, wipe 1.5, spiral z-hop, seam back, wipe on loops),
  preset speeds: `majina_treads_x5_abs.gcode` (11 h 42 min, 62.6 g; 1 tread = 2 h 23 min, 6 would be ~14 h). Started 2026-11-03 03:54 (glue applied): stopped 04:29 on the first layer by "Thermal Runaway, system stopped! Heater_ID: E0" (OctoPrint then force-sent M112): hot end at full power (@:127) held only 231.9 of 240 °C, bed 105 fine. Cause: the silicone sock had fallen off the heater block (user). The trip was valid: protection stays 40 s / 4 °C (a 60 s / 10 °C build was flashed briefly and reverted). Firmware back to main (9ba596d hex, 40 s / 4 °C, verified). Restarted 2026-11-03 with the sock refitted, bed cleaned and re-glued; result pending.
- 2026-11-04 treads x5 (fixes version, `majina_treads_x5_abs.gcode`) finished: still strings and a rough, wavy bead on the top edges (last layers), rough top end faces. The movement fixes removed (ABS = PETG movement); one change added: a bit of fan (20-40 % on layers under 45 s, 40 % on overhangs/bridges; with 5 parts the layers are long, so only overhang/bridge fan runs, M106 S102). `majina_treads_x5_abs_fan.gcode` (11 h 29 min, 62.6 g) started 2026-11-04 06:12: near the end (~80 %) the nozzle knocked a part over; the seam column was there again. Cause: standing on its profile end the tread had 315 mm2 bed contact for 40 mm height (+650 mm2 steep overhang), and z-hop was 0 (removed with the 'fixes'). The first batch, with the 0.4 hop, lost no part. Fix: z-hop 0.4 Normal Lift back (user); treads now lie on the 80x40 face (3200 mm2 contact, 28 mm tall, ~no overhang): `majina_treads_x5_abs_flat.gcode` (8 h 48 min, 55.5 g) sliced. Rule: tall parts never on a small footprint; compare bed contact / height / overhang for each candidate orientation before slicing.
- 2026-11-04 next treads x5 standing (user: keep the orientation, fix the seam): scarf seam on outer walls (`seam_slope_type` external, `seam_slope_conditional` 0 = on every loop, start/end ramp over 20 mm in 10 steps; process preset), z-hop 0.4 Normal Lift back, nozzle 230 after the first layer (240 on it). `majina_treads_x5_abs_scarf_230.gcode` (11 h 55 min, 62.6 g); then layer-cooling slowdown off for ABS and PETG (user) -> `majina_treads_x5_abs_scarf_230_noslow.gcode` (same time). Start on the user's go. Changes vs the knocked batch: scarf, 230 °C, z-hop 0.4, slowdown off (on the user's request for a fix).
- 2026-11-04 retraction 1.2 mm for ABS again (user). `majina_treads_x5_abs_r12.gcode` (11 h 56 min) copied to the SD card as `TREADS5.GCO` (print from SD: USB dropped twice, 11-03 04:34 and 11-04 17:04).
- **The ABS profile that worked before Marlin 2** (Simplify3D 4.1.2 'ABS (modified)', files on the printer's SD card, e.g. korpus_1.gcode 2026-06-28): nozzle 240, bed 100, fan 20 % from layer 2 and 30 % from layer 3 (bridges 30 %), min layer time 12 s (slow to 80 % at most), retraction 1.4 mm at 20 mm/s + 0.2 extra restart, Z-lift 0.6, wipe 5 mm while retracting, retract only for travel > 3 mm, start points 'optimize for fastest' (seam spread, not aligned), 6 perimeters inside-out, default speed 80 mm/s with outlines at 50 % (40 mm/s) and solid infill 80 %, width 0.48, extrusion multiplier 1.0 (old firmware E 142).
- 2026-11-04 restart extra 0.2 mm for ABS (user; PETG stays 0): retract 1.2, unretract 1.4. `majina_treads_x5_abs_r12_x02.gcode` (11 h 56 min) on the SD card as `TREADS5.GCO`. Open suspicions (not settings): the new hot end's thermistor may not match the EPCOS table (real temperature higher than shown: check with a thermocouple or the thermistor model); ~9 % less plastic than the old setup (flow 0.926 vs old E 142 + multiplier 1.0): single-wall flow test.
- 2026-11-04 speeds 1.8x in the ABS process preset (user; 2x judged too much): walls/top/gap/bridge 36, sparse + internal solid infill 54, support 45/36; first layer unchanged (20/30). Nozzle 240. `majina_treads_x5_abs_1p8x.gcode` (7 h 47 min, 62.6 g; no buffer underrun predicted) on the SD card as `TREADS5.GCO`. Printed from SD 2026-11-06: seams better (scarf seam works: a small even stitched line), surface bad (photos): the 80x40 faces show infill print-through (vertical streaks at infill spacing, wavy curled layers between, smooth frame at the edges), echoes after the holes on the end face (ringing), a mass of strings across the inner slot. Decided 2026-11-06 (user): ABS back to PETG speeds and PETG retraction (0.8, restart extra 0); PETG already read 0.8 / 0. Applied and saved 2026-11-06: ABS CR-10 retraction 0.8 / restart extra 0; ABS process speeds = the PETG process (walls/top/gap/bridge 20, infill 30, support 25/20). Bed 105 -> 100 (user, same day: rough band at the bottom, edges even out higher up). Fan 40-50 % on every layer, overhangs 60 %; bed 100 first layer, 95 after (user, same day). Not re-sliced yet (plate empty after the PC restart).
- 2026-11-12 speeds 1.2x (user: the bed was most of the earlier trouble): walls/top/gap/bridge 24, infill 36, support 30/24, first layer 20/30. Saved in `0.20mm ABS parts @CR-10`. First use: dollhouse lift cabin print 1 (back + right wall + floor nested in the back's window, centred, no supports) `majina_lift_print1_back_side_floor.gcode` 9 h 50 min, 73.9 g. Reverted the same day (user: keep the proven PETG speeds); print 1 re-sliced at 20/30: `majina_lift_print1_back_side_floor_1x.gcode` 11 h 1 min, 73.9 g. 1.2x saved only ~11 %.
- 2026-11-13 lift cabin print 1 (`majina_lift_print1_back_side_floor_1x.gcode`, PETG speeds, bed 100/95, fan 40-50 %, retraction 0.8) finished: **good** (user), only a bit of stringing. These are the proven ABS settings (section at the top).
- 2026-11-13 lift cabin print 2 (left wall + roof, side by side, centred, no supports): one trial change against the stringing (user): retraction 0.8 -> 1.0 mm as an unsaved override for this print only (the saved preset stays 0.8, restart extra 0). `majina_lift_print2_left_roof_r10.gcode` 5 h 28 min, 36.4 g, started 2026-11-13 ~08:37 Riga via OctoPrint (glue applied). If the strings are fewer and no gaps at restarts: ask whether to save 1.0 in `ABS CR-10`.
- 2026-11-14 lift rail (44 x 360 x 19.2, wall face down, diagonal 45 deg across the bed, centred, no supports, brim 5,
  skirt off for this plate only: brim + 2 skirt loops overflowed the 300 bed by 0.7 mm), proven presets unchanged
  (retraction 0.8): `majina_lift_rail_fit03.gcode` 10 h 56 min, 75.98 g, started 08:24 Riga via OctoPrint (the user
  reported the printer ready). Rail 0.3 mm per side to the printed sleeve (user sands). Result pending.
- 2026-11-14 the diagonal lift rail FAILED: the probe pushed the left bed clips and the duct ran into a right clip
  (stopped 11:13, OctoPrint "Offline after error"). Cause: the part reached into the corners; fix = clip keep-out zones
  in the printer preset (skill cr10-printing section 1) and the rail split into two pinned halves:
  `majina_lift_rail_halves_tongue.gcode` (flat tongue joint instead of pins, user) 11 h 25 min, 77.6 g, sliced, waiting for the go.
- 2026-11-14 lift rail 520 mm as two 260 mm halves (tongue joint), user: must end before 24:00. Per-plate unsaved
  overrides, presets untouched: sparse infill gyroid -> zig-zag, 20 -> 15 %, 60 mm/s; internal solid 60; inner walls 35;
  outer walls and top stay 20. 16 h 09 min -> 10 h 55 min, 105 g (`majina_lift_rail_520_fast.gcode`, started 11:58
  Riga). Gyroid infill alone cost ~2.3 h (acceleration 500 on its curves). Result pending.
- 2026-11-14 dollhouse lift rail (520 mm, dovetail head on a 10 mm neck), `majina_lift_rail_520_fast.gcode` (10 h 55 min, 105 g): printed, but the head breaks off at the neck with little force (user, 2026-11-15). It had been sliced "fast" for speed: 15 % rectilinear infill (instead of 20 % gyroid), inner walls 35 / infill 60 mm/s, 3 walls, so the neck was mostly sparse infill. Rule now in skill fdm-printable-design 3e: speed-ups never lower infill/walls of a load-bearing part; thin load-bearing sections print solid and never lie in a layer plane.
- 2026-11-17 cat feeder mid_lower + mid_upper + battery_tray (flat on the big outer faces, centred, no supports, proven
  presets unchanged): `cat_feeder_mid_lower_mid_upper_tray_abs.gcode` 14 h 05 min, 76 g, started 07:52 Riga via
  OctoPrint (glue applied, user's go). The 2026-11-16 STLs of these parts were broken (434-7284 bytes): check STL size
  / triangle count after every SolidWorks export. The PC dropped off the network ~08:10; the user
  reports the print still running. Result pending.
- 2026-11-20 cat feeder plain disc, flipped (flat face on the glass, bevel on top), proven presets unchanged:
  `cat_feeder_plain_disc_abs_flipped.gcode` (estimated 2 h 43 min, ran 3 h 08 min, OctoPrint: finished, no errors).
  The disc came out 1.5 mm instead of 2.0, the inner layers showing with fuzz: the last 2-3 layers barely extruded.
  Cause (user): the silicone sock had slipped off the heater block again (as on 2026-11-03), melted and blocked the
  print: the nozzle could no longer lay the last layers. OctoPrint reports nothing in this case. Before every ABS
  print: check that the sock sits fully on the block.
- 2026-11-20 same disc reprinted WITHOUT the sock (user: "just damn print it", after the nozzle refit + G29, offset
  -2.15 unchanged): 67 min in (layer 5, Z 0.8), "Thermal Runaway, system stopped! Heater_ID: E0", OctoPrint M112. The
  bare block held 240 only at @:122-127 of 127 (full power) for the whole hour; when the layer fan stepped to S125 it
  fell to 232. A bare block cannot print ABS at 240 here: refit the sock. Watching a print, read the heater power
  (@:), not only the temperature: @ >= ~120 of 127 is no reserve (I reported "holds fine" from temperature alone).
- 2026-11-20 evening, cat feeder plain disc again (no sock change since the afternoon runaway, new PID 30.60 / 3.93 / 59.54
  from M303 at 240 with fan 50 %): ran 1 h at 240 with the fan OFF already needing @117-122 of 127 (92-96 %); the first
  M106 S125 (49 %) at 18:51:56 put the heater at @127 and the nozzle fell steadily 240.1 -> 235.0 in 198 s (~1.5 °C/min),
  Marlin "Thermal Runaway ... E0" at 18:55:15, OctoPrint M112. The trip is right. Root cause open: the hot end has lost
  power or insulation (it held 230 at ~60 % on 11-01). Next: heater cartridge resistance at its plug and the board
  terminal (12 V 40 W ~3.6 ohm), sock seated, PSU voltage. Do not start a 240 °C ABS print until it holds 240 at <= ~75 %.
  Concluded 2026-11-20 (user): power shortage, not a fault. Heater cartridge 5 ohm = 29 W at 12 V (30 W class), wires and
  insulation fine, thermistor 67 k warm (fine); the part-fan duct blows onto the heater block, so any fan takes more than
  the ~5 % reserve. Fix: 12 V 40 W cartridge (3.6 ohm, 6 x 20) and/or the duct aimed below the block; until then ABS only
  at lower nozzle temperature / low fan with the user's OK.
- 2026-11-21 top disc v4 (`catfeeder_v1g2_disc_plain_v4hole_abs.gcode`): holes in the first layer in a few places.
  Cause (user): the Z offset had been set by a paper test with the nozzle at 150 °C and an 80 °C bed. Paper test redone
  at printing temperatures (bed 100, nozzle 240): no drag at -2.15 and -2.25, drag at -2.35 -> M851 Z-2.35 saved
  (EEPROM + Configuration.h). Rule: the paper test always at printing temperatures.
- 2026-11-21/22 with the new Z offset -2.35: cat-feeder base `catfeeder_v1g2_mid_lower_abs.gcode` (10 h 38 min, 59 g) and
  twin gear + holder + spacer `catfeeder_v1g2_idler_holder_spacer_abs.gcode` (4 h 57 min, 31 g) finished; the plate print
  judged **good** (user). Nozzle held 240 at 76-83 % heater power with the sock on.
- 2026-11-23 holder v2 + outer spacer + pinion (`catfeeder_v1g2_holder2_ospacer_pinion_thick_abs.gcode`, 3 h 39 min): clogged about halfway up, the job ran on to "done" printing air, parts broke. Second mid-print clog (10-26 PETG the first). Hot end held 240 at ~80 % power on the 30 W heater, no thermal error. Suspected heat creep (enclosure warms over hours, door closed, bed 95); not proven: the serial log (C:\hw\tools\octoprint\data\logs\serial.log, @ every 2 s) can date the clog by the power drop. Same day: 40 W heater fitted (user), PID 27.25 / 3.39 / 54.69, retraction 0.6 (user).
- 2026-11-23 evening: holder alone (`catfeeder_v1g2_holder2_abs_r06.gcode`, 3 h 13 min, 19.6 g, retraction 0.6, pocket support) on the new 40 W heater finished 23:44 with no clog, print perfect (user): 240.0 held all print at 47-53 % heater power (avg 50 %). Watch heater power `@` from serial.log (C:\hw\prints\op_watch2.ps1); a steady power means plastic is flowing.
- 2026-11-24 motor pinion (12 teeth m1.5, hub 16 mm) alone, teeth on the bed: support OFF on purpose. The hub overhangs the tooth roots by only 0.9 mm in the gaps, and auto support put pads between the teeth (on the meshing flanks); hub-down would hang the tooth tips 2.5 mm out. Exception to "overhangs always supported": no support inside gear tooth gaps. `catfeeder_v1g2_pinion_thick_abs.gcode` 29 min, 1.8 g.
- 2026-12-04 cat feeder top disc (disc_plain v1_gear2) MIRRORED for the opposite rotation (user: the bevel must lead
  the other way; the gear disc not reprinted): `C:\hw\prints\cat-feeder\disc_plain_v1_gear2_mirrored.STL` (x -> 128 - x,
  the plane through the axle and the opening; same volume), flat face on the glass, bevel up, centred, proven presets
  unchanged: `catfeeder_disc_plain_mirrored_abs.gcode` 2 h 49 min, 21.1 g, started ~20:20 Riga via OctoPrint on the
  user's "printer ready". Result pending.
