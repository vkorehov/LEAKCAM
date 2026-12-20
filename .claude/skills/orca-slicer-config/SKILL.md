---
name: orca-slicer-config
description: Read, change and reason about the OrcaSlicer settings for the CR-10 (presets PETG CR-10 / ABS CR-10, 0.20mm enclosure parts @CR-10, CR-10 Marlin 2 ABL 0.4) through the orac-mcp server - which key lives in which preset, the edit order, the current values and why, and which symptom maps to which setting (melting small features, sagging bridges, under-extrusion, stringing, first layer). Use before changing any slicer setting or when a print shows a defect that a setting could cause. Printing itself, OctoPrint and the printer: skill cr10-printing.
---

# OrcaSlicer config for the CR-10

## How to change settings

- **Read first:** `get_config(keys=[...])` gives the merged values in use; `find_config_keys("fan")` finds key names;
  `get_preset_config(type, name)` reads a preset without selecting it.
- **Write:** `edit_preset(type, name, {key: value})` saves into the named preset (values as strings, e.g. `"100"`,
  `"25%"`). It also **selects** that preset: edit the **filament preset before the print preset** and check
  `get_status` afterwards (printer `CR-10 Marlin 2 ABL 0.4`, filament `PETG CR-10`, print `0.20mm enclosure parts @CR-10`,
  nothing in `modified`).
- **Per object, never in the preset:** fuzzy skin (a modifier shell, skill cr10-printing section 8), top pattern
  (`top_surface_pattern: hilbertcurve` on visible tops), height-range overrides (`set_height_range`).
- **Never:** custom G-code or post-edits (user rule): everything must be a setting the user sees in Orca.
- Record every change here (the table below) and say why; the user wants to reproduce it with Print plate.

## Where keys live

| Preset | Keys (examples) |
|---|---|
| filament (`PETG CR-10`, `ABS CR-10`) | temperatures, `filament_flow_ratio`, `filament_max_volumetric_speed`, all fan keys (`fan_min/max_speed`, `fan_cooling_layer_time`, `overhang_fan_speed`, `enable_overhang_bridge_fan`, `close_fan_the_first_x_layers`), `slow_down_*` |
| print (`0.20mm enclosure parts @CR-10`; ABS: `0.20mm ABS parts @CR-10` = same + raft 3, skill cr10-abs-printing) | speeds, `bridge_flow`, `thick_bridges`, `bridge_speed`, walls/infill/top/bottom, supports, seam |
| printer (`CR-10 Marlin 2 ABL 0.4`) | retraction (`retraction_length/speed`, `deretraction_speed`, `retract_restart_extra`, `retraction_minimum_travel`), start/end G-code, bed shape |

## Current values (PETG, read 2026-10-20)

| Key | Value | Why |
|---|---|---|
| `nozzle_temperature` / initial | 230 / 235 °C (2026-12-19; 240/245 tried 2026-12-18) | small features melted hotter |
| `filament_max_volumetric_speed` | 6 mm³/s | PETG on this hot end |
| `filament_flow_ratio` | **0.95** | **open:** prints look under-extruded; calibrate (Orca flow test) before changing, don't guess |
| `fan_min/max_speed`, `fan_cooling_layer_time` | 30 / 80 %, 45 s, `reduce_fan_stop_start_freq` 1, `close_fan_the_first_x_layers` 1 | PETG: off on layer 1, then at least 30 % always, up to 80 % on layers under 45 s (user 2026-12-18; before: fan only on short layers, and a multi-part plate got none) |
| `enable_overhang_bridge_fan`, `overhang_fan_threshold` | on, 25 % | |
| `overhang_fan_speed` | **100 %** (was 70, 2026-10-20) | tiny bridges over the LED windows melted |
| `slow_down_for_layer_cooling`, `slow_down_layer_time`, `slow_down_min_speed` | on, 10 s, 10 mm/s | 5 mm/s let the nozzle sit on small features and melt them |
| `bridge_flow` | 0.95 | do not lower further: prints are already under-extruded |
| `thick_bridges` | off | round thick lines droop on short spans |
| `bridge_speed` | 20 mm/s | user's speeds: whole model at first-layer pace |
| `filament_retraction_length` / speeds | 1.0 mm (2026-12-19, user), 25 / 25 mm/s | Bowden, bi-metal heat break: 0.2 strung and starved small perimeters, 1.0 printed clean; never change without the user |
| `gap_fill_target` (process: both PETG and ABS presets, user "enable for all presets") | everywhere (2026-12-20; was `nowhere`) | clamp collars printed two loose lines with a gap between |
| `retract_restart_extra`, `retraction_minimum_travel` | 0.2 mm (2026-10-21), 2 mm | gaps right after travels: +0.1-0.2 extra, not more retraction |

## Symptom -> setting

- **Thin rim or edge sags into a curve, glossy:** not a slicer problem first: the model needs >= 1.2 mm there (skill
  fdm-printable-design). Meanwhile a height-range modifier with the fan at 100 % over that height.
- **Tiny bridges (LED windows) melt or sag:** `overhang_fan_speed` 100 (done); if still bad, a sacrificial 0.2 mm skin
  in the model, cut open after printing. Not lower `bridge_flow`.
- **Under-extrusion everywhere** (thin walls, gaps in tops): first the hot end (holding power, temperature sag under
  load; skill cr10-printing), then a flow calibration; `filament_flow_ratio` 0.95 is a suspect.
- **Under-extrusion only at line starts after travels:** `retract_restart_extra` +0.1-0.2 or slower deretraction.
- **Narrow strips print as two loose lines with an empty gap between** (LED clamp collars, 2026-12-20: a 2.2 mm
  hole with only 0.9-1.0 mm of plastic to the outer edge; the cradle's wide areas on the same plate were solid):
  the process wants 3 walls of ~0.45 mm per side (~2.7 mm); a strip narrower than that gets one wall line from each
  side and the leftover sliver, under one line wide, is dropped. The process preset already had `wall_generator`
  arachne, `detect_thin_wall` 1 and `filter_out_gap_fill` 0, but **`gap_fill_target` was `nowhere`** (gap fill off
  everywhere, inherited): set to `everywhere` on 2026-12-20 (the four clamps then get ~1.5 mm of gap fill filament,
  so it fills slivers only; a strip under ~2 line widths still needs the model fix).
  Model first, though: such a strip breaks the screw-hole rule (skill fdm-printable-design 3c); widen it to
  >= 1.2 mm. Not a flow or extruder fault: check how wide the strip is in the model before touching flow.
- **Stringing:** retraction length (with the user), temperature 5 °C lower; wipe stays 0; z-hop 0 except as a filament override where needed (ABS 0.4 mm, user 2026-10-31).
- **First layer strands apart / too squished:** Z offset (paper test, skill cr10-printing), not flow.


## Retraction lives in the filament presets (user, 2026-11-02)

No inheritance: `filament_retraction_length`, `filament_retract_restart_extra`, `filament_retraction_speed`, `filament_deretraction_speed`, `filament_wipe`, `filament_wipe_distance`, `filament_retract_before_wipe`, `filament_z_hop`, `filament_z_hop_types` are set explicitly in every filament preset (never `nil`). PETG CR-10: 0.8 / 0 / 25 / 25 / off / 1 / 70% / 0 / Normal Lift. ABS CR-10: the same as PETG except z-hop 0.4 and retraction 0.6 mm (user 2026-11-23, after the mid-print clog of the holder plate) (user 2026-11-06, after 1.2 + 0.2 restart extra left a mass of strings on the 1.8x treads; the 2026-11-02 wipe / spiral-hop set did not help either). A new filament preset gets all of them too. Change retraction only with the user's OK.
