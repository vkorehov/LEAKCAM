---
name: fdm-printable-design
description: Design rules for parts that will be FDM 3D printed (LEAKCAM enclosure, cradle, clamps, any printed part modelled in SolidWorks or CAD scripts) - minimum wall/feature 0.6 mm, the printer's +0.2 mm, overhangs and support-free orientation, flat print faces, snap fits. Use before adding or changing any cut, boss, rib, clip or clearance on a printed part, and when reviewing a part for printability.
---

# FDM printable design rules

The user's printer: FDM, prints about **0.2 mm more plastic** than modelled.

## 1. Minimum feature size: 0.6 mm

- No wall, rib, bar, web, sliver or tab thinner than **0.6 mm** anywhere, in any direction.
  This includes what is LEFT between two cuts, between a cut and an outline, between a hole and
  a pocket, between a counterbore and a face.
- When a new cut lands near an existing cut or edge, either keep >= 0.6 mm of material or
  **merge** the cuts (extend the cut through the remainder). Never stop a cut 0.1-0.5 mm short.
- Check every cut against its neighbours numerically before building: list the rectangles /
  circles of the part's outline and cuts and compute the gaps (a gap in (0, 0.6) is a defect).
  Typical misses: a cut stopping 0.1 short of a groove wall; two slots 0.59 apart; a hole
  tangent to a pocket (SolidWorks also fails on exact tangency: keep >= 0.05 or merge).
- Tiny steps (< 0.2 mm) on faces are fine; thin *walls* are not.
- **Free edges and rims: at least 1.2 mm** (two extrusion lines; user, 2026-10-19). A rim where two faces meet
  at a sharp angle, or the open top edge of a wall, holds too little plastic: it overheats, sags into a curve and
  melts (LEAKCAM cover, 2026-10-16 print: a straight top edge came out curved and glossy). Thicken it on the
  inside (the outer form is frozen) and take the material back elsewhere; tiny bridges melt the same way, so
  give them the bridge fan at 100 %.

## 2. Clearances

- Tight / press / snap fit between printed parts: design **0.2 mm** clearance (printed: tight).
- Free fit (parts must slide): 0.2 + 0.2 = 0.4 mm designed.
- Holes print small: thread-forming M2 pilot 1.6, clearance 2.1-2.4.

## 3. Supports: avoid them

- Choose each part's print orientation first, then shape it so no surface facing down is
  flatter than **30 deg from horizontal** (the user's printer handles 30 deg slopes, e.g. the LED
  chamfers), except short bridges.
- No sharp overhanging transitions: where a ceiling or step would hang, use a **45 deg chamfer**
  so the layers step out gradually (gravity does not fight the plastic, the surface prints smooth).
- Keep one big **flat face** per part to lie on the bed (e.g. the cradle's battery face: one
  plane, no grooves or recesses on it; recesses on the bed face become bridges).
- Bosses must start on the bed face or grow from material below; a horizontal cylinder or a boss
  starting above the bed needs a flat/teardrop extension down to the bed.
- Bridges up to ~10 mm are fine; horizontal holes > 6 mm: teardrop or accept slight sag.
- Text/feature on the bed face: only cuts, never bosses.

## 3b. Supports and bosses: rectangular, joined to a wall

- No round supports, bosses, posts or sleeves on printed parts. Every boss, pilot sleeve, foot or post
  is a rectangle (square round a hole), and it runs out to the nearest wall, frame or block so it grows
  from material and never stands alone in the air. Round is only for holes (pilots, bores).
- A support that ends within ~3 mm of a wall, skin or another block reaches it (no thin gaps or
  ledges between them).
- No thin or small free-standing supports either (ribs, posts, tabs, pins under ~2 mm across, or tall
  and slender): they wobble or break while printing. Make them >= 2 mm across and merge them with the
  nearest edge (wall, skin, frame, other block) so they grow out of solid material. Audit all of them
  in one pass, not one at a time.
- Before building, list every boss/support feature (grep the circles=... boss=True features and any
  cylinder kept solid) and convert all of them: the user caught them one by one twice
  (board-screw boss, cradle foot, lens supports, camera pilots, LED bosses).

## 3c. Screw holes: >= 1 mm of material all round

- Every screw hole (pilot, clearance hole, counterbore) has at least 1.0 mm of solid material round it
  over its whole length. The only openings are where the screw goes in, and where it comes out if it
  passes right through. Never a hole that breaks out sideways into a cavity, a hollow or the outside:
  it looks bad and prints badly.
- The boss/block round a hole is therefore at least hole radius + 1.0 on every side (and wider where
  a hollow, pocket or skin comes near).
- **Aim for 1.2 mm, not 1.0:** a strip of plastic must be wide enough for whole wall lines, or the slicer leaves
  it open. LEAKCAM LED clamps (2026-12-20): 0.9-1.0 mm from a 2.2 mm hole to the collar's outer edge printed as two
  separate lines with an empty gap between (one line from each side, the sliver dropped), while the wide cradle on
  the same plate came out solid. Measure the narrowest strip from each hole to the outer edge, layer by layer, on
  the print STL (trimesh section, `hole.exterior.distance(outer.exterior)`); slicer side: skill
  orca-slicer-config, "Symptom -> setting".
- Check it on the built parts, not on the plan: sample a ring at radius r + 1.0 round each hole's axis
  along its length; every point must be inside the part (LEAKCAM: mechanical/enclosure/check_screws.py).

## 3d. Cuts meeting circles and cylinders: always tangent

- A straight cut that joins a round hole, counterbore or bore (a slot widening a counterbore, a lip or
  rebate gap over a slanted bore, a pocket running into a hole) meets it **tangent**: its straight edges
  are the tangent lines of the circle (rectangle width = the diameter, centred on it), its depth the
  round feature's own depth - never deeper, never a few tenths wider or narrower (that leaves steps,
  slivers and cusps the user calls ugly).
- A slanted cylinder crossing a plane opens as an ellipse: compute the ellipse's extent in that plane
  (semi-axis r / |cos angle| along the tilt) and make the joining cut end exactly on it.
- No hand-rounded numbers for these edges: derive them from the circle's centre and radius in code.

## 3e. Thin load-bearing sections: never along a layer plane

Incident (dollhouse lift rail, 2026-11-14): a dovetail rail (head 22 mm wide on a 10 mm wide, 2 mm
long neck, sharp inner corners), 520 mm long, broke easily at the neck. It was sliced "fast" on request
for speed (`majina_lift_rail_520_fast.gcode`): 15 % rectilinear infill instead of 20 % gyroid, inner
walls 35 / infill 60 mm/s, 3 walls. 3 walls fill only ~2.7 mm of a 10 mm neck: the rest of the neck's
section was 15 % infill, i.e. mostly air. FDM parts are also 3-5x weaker across layers (layers peeling
apart) than along the extrusion lines, so a neck lying in a layer plane breaks first.

- **Find the weak spots in advance, while designing, and give them more plastic** (user, 2026-11-15):
  before the model is shown or sliced, go through every part for the places that will carry load and
  are thin (necks, tabs, hooks, post roots, narrow bridges between holes or cut-outs, the material
  round screw holes) and thicken them in the model: wider/longer necks, fillets at inner corners, ribs
  or gussets, more wall around holes. A weak spot is fixed in the geometry first, then backed by the
  slicer settings below; never left for the slicer alone.
- **Speeding up a print never touches strength settings** (infill density/pattern, walls, top/bottom
  layers) of a part that carries load. A request to "speed up" is not permission to thin the part.
- **Load-bearing parts print at the proven speeds** (ABS/PETG: walls 20, infill 30 mm/s), not faster:
  faster lines cool sooner and come out of the hot end cooler (closer to its melt limit), so layers fuse
  less, and ABS layer bonding is weakened further by the part fan. The broken rail ran inner walls 35 and
  infill 60 mm/s. Speed-ups only for parts that carry no load, and only after asking.
- **Thin load-bearing sections print solid**: enough walls to fill the neck from both sides
  (walls >= neck width / (2 x 0.45 mm)), or a modifier with 100 % infill over the neck; never sparse
  infill inside a neck, tab or hook.

- Before choosing a print orientation, find each part's **thinnest section on the load path**: a neck
  (dovetail, T-slot, rail head), a tab, a hook, the root of a post or a clip.
- That section must **not lie in a layer plane**: the layer planes must contain the load direction, so
  each layer runs continuously from the base through the neck into the head. For a rail or any
  extruded profile with a neck: print it on its side (the profile standing, the length along the bed)
  and deal with the overhangs that orientation creates (chamfer them to 45 deg, or support them).
- If the orientation cannot change: make the neck at least as wide as half the head and at least
  4 mm in the load direction, and round its inner corners (r >= 1 mm). Sharp inner corners at a neck
  concentrate the stress right where it is thinnest.
- Report it: for each part, the thinnest load-bearing section and how the layers run through it
  (workflow step 2). A load-bearing section parallel to the layers is a failed design: fix it before
  slicing.

## 3f. One cut at a time: enumerate its faces, no accidental contacts

User rule, 2026-12-17 ("after each cut! please watch for accidental contacts, and make sure you dont do them!",
"enumerate faces which result from cut"). A day of batched thin-wall rules each made new slivers, openings and
corner cuts elsewhere; the parts went from "almost correct" to "disaster" and were restored (cd7e70bb4).

- **One cut (or fill) per step**, inside only (the outside is frozen: never a seat, chamfer, truncation or bulge on
  the outer surface, even under "work on your own").
- **After each cut, enumerate the faces it made** (SolidWorks: the feature's `GetFaces`; build123d: faces of the
  result not in the part before) and, for each: its box, its area, and its nearest distance to every other face of
  the part (other cavities, the outer skin, the seam, screw holes, legs, LED seats).
- **Any new face closer than 1.2 mm to another face, or touching one, is an accidental contact**: a sliver, fin,
  knife or opening. Change or undo that cut before the next one; never leave it for the next round.
- **No tiny faces, no thin features, no cuts on unrelated surfaces** (user, 2026-12-17): a cut touches only the
  faces of the feature it is for. A new face under ~1 mm2 or narrower than 1.2 mm, a strip/step/notch it leaves on a
  face it had no business with, or any new thin feature fails the step: reshape the cut (extend it to the next real
  face, or keep it off that surface) instead.
- **Thin cuts are collateral damage** (user, 2026-12-17): every sliver, fin and knife edge so far was a side effect
  of a cut made for something else (the hollow, a pocket, a bore, a seat) reaching too close to another face, and the
  "fix" cuts (hulls of thin points, user_cuts rounds 2-3) made more of them. So: shape each cut from the start to
  stay 1.2 mm off every face it is not for (stop it short, or run it on into the neighbouring cavity so no wall is
  left between them); never clean up a thin leftover with another cut - remove its cause (the cut that made it) or
  fill it (more plastic, inside only).
- Also each step: the outer surface unchanged (point test against the form) and the thin-wall audit diffed against
  the step before (a new spot = a contact the cut made).
- Show the user only a step that passed all of this.

## 4. Snap fits

- Cantilever clips continuous with a wall or lip (printed in one piece), bending in the layer
  plane; strain < ~2 % (PLA/PETG): length >= 3 mm for a 0.45 mm tab with a 0.3 mm bead.
- Give every clip flex room >= bead + 0.2, and cut any neighbouring part (cradle, rails) out of
  that room — check the neighbours, not only the mating part.

## 5. Workflow

1. Before building: numeric gap check of the new cuts (rule 1), clearance (rule 2).
2. After building: interference in the assembly, and an overhang check for the chosen print
   orientation (area of faces facing down flatter than 30 deg from horizontal, excluding the bed face),
   and the layer check of rule 3e (no thin load-bearing section in a layer plane).
3. Report the print orientation of each part with its result.
