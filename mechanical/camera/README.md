# Camera model

`Arducam_B0370_OV5647_M12.step`: Arducam B0370, an OV5647 board in the Raspberry Pi camera v1.3
format with an M12 lens holder, from UCTRONICS
(https://www.uctronics.com/download/Mechanical_Drawing/B0370.STEP, downloaded 2026-09-30, kept here
so it is not fetched again). The LEAKCAM cameras (EXTERNAL_PARTS.md, part 4: Aideepen OV5647, 222
degree) are the same board format: 25 x 24 mm, four holes 2 mm in from the edges on 21 x 12.5 mm,
15-pin FFC connector on the lens side at one short edge, M12 x 0.5 holder.

Not the real lens: B0370's lens is a 14 x 14 x 9 mm low-distortion one. The 222 degree fisheye has a
larger front element; its diameter and height come from measuring the part.

In the model: board 25 x 23.9 mm (x -12.5..12.5, y -16.88..6.98), board + parts z -2.38..0,
holder 22 x 14 mm z -7.58..-2.38, lens z -16.58..-7.58 (z negative towards the lens).

## Both orientations (2026-10-24; not for the motorised-focus cameras)

Since 2026-12-16 (user) the AF-120 cameras are placed **one way round only** (section "Placement of the
motorised-focus cameras" below). What follows is the rule for the old
222 degree / B0370 boards. The enclosure took each camera as modelled and rotated 180 degrees about the lens axis (camera y -> -2.2 - y;
DESIGN.md "Camera orientation", bugs/bug-005). Rotated, the FFC connector sits at the antenna-end edge and the flex
runs under the camera and turns round that edge into it (S route): ~83 mm cable for the top camera (J4), ~70 mm for
the bottom one (J5), measured in fit.SLDASM with this model (10 cm cables for both). Re-check with the 222 degree
boards when they arrive.

## The stopgap camera is a different board (2026-10-24)

The Pi camera v1.3 clone from anodas.lt (bench tests only) does not match this model and is not what the enclosure
is for: board 24.6 x 23.92, holes ~21 x 12.7, the lens on the hole row nearest the FFC edge, a separate sensor
module with an 8.76 x 1.32 connector strip on the lens side, and a 22.3 wide, 2.5 high, 6 mm deep 15-pin FFC
connector apparently on the back (measured by the user). It is not put into the model or the enclosure.

## The 222 degree camera, measured (2026-11-11, the user, calipers)

The real board arrived; the model above is the B0370's. **OV5647_222.SLDPRT** is the camera now: built as native features from these numbers, then made precise by hand in SolidWorks (the user, 2026-11-11: the components on the lens side, 1.2 mm over the board from the connector to the far edge; the holder standing on them, 8.4 mm over the board; the connector 5.4 deep). The part is the master: change it in SolidWorks, not by a script.

| What | Measured | B0370 model |
|---|---|---|
| Board | 25.03 (the FFC edge; 25.1 first) x 24.3 mm | 25.0 x 23.9 |
| Mounting holes, centre to centre | 20.8 (along the FFC edge) x 13.5 mm | 21 x 12.5 |
| Hole diameter | 2.25 mm (M2) | |
| Board thickness | ~1.15 mm | |
| Board corner radius | ~0.3 mm | |
| Lens holder (M12) | body 13.8 x 13.8 mm, two screw ears: 22.45 mm over the ears; each ear ~4.3 out from the body x ~4.53 wide (13.8 + 2 x 4.3 = 22.4); the ears point along the 25.03 edge (the FFC edge); the square part ~3.5 mm high above the board | 22 x 14, 5.2 high |
| Lens holder, round collar | on the square part: outer 14.45 mm, bore 11.3 mm (M12 x 0.5), ~5.15 mm high; holder ~8.4 mm high in all over the board (3.5 + 5.15 = 8.65: one of them approximate) | |
| Back (away from the lens) | flat but for the holder's two screw heads: 3.2 mm across, ~0.8 mm proud | |
| Hole row away from the FFC edge | centres 2.24 mm from that edge and 2.24 mm from the side edge | ~2 mm |
| Hole row nearer the FFC edge | 13.5 mm from the first row: 8.56 mm from the FFC edge | |
| Holes along the row | 2.24 and 23.04 mm from one side edge (1.99 mm from the other) | centred |
| FFC connector | 22.15 mm wide (22.12 first), centred (~1.44 mm from each side edge), 6 mm deep, 2.6 mm high, its outer face 0.3 mm in from the board edge | |

The FFC connector is on the 25.03 mm edge (the hole rows run along it), on the lens side, at the edge away from the lens (as in the B0370 model).

The 222 degree lens (M12_fisheye_222.SLDPRT, build_lens.py): threaded part 11.8 mm across, ~8.4 mm long; the front
with the glass 16 mm across (build_lens.py estimated BODY_D 15, GLASS_D 11). The front: a 16 mm
cylinder ~3 mm high, then the glass as an elliptic dome ~2 mm over it: the front ~5 mm in all from where the 16 mm
starts.

## The motorised-focus camera, measured (2026-12-16, the user, calipers)

The product camera on both sides (EXTERNAL_PARTS.md part 6, "AF-120"). No usable 3D model exists online (Arducam
B0176's STEP is truncated on the vendor's server; GrabCAD's "OV5647 AF" is a long-flex Pi Zero module; Raspberry Pi
Camera Module 3 has a bigger 10.9 mm can): the part is built from these numbers.

| What | Measured |
|---|---|
| Board | 24.49 x 23.36 mm (smaller than the 222 degree board's 25.03 x 24.3) |
| Board thickness | 1.1 mm |
| FFC connector | plastic body 22 x 5.5 mm, 2.24 mm high |
| Sides | components (~1 mm high: crystal, regulators) and the FFC connector on the back; the camera on the other side, flat but for the camera itself (the user) |
| Camera can (metal) | 8.6 x 8.6 mm; its top ~4 mm over the board with the camera pressed down onto it; the top corners chamfered 0.5 mm deep (3.5 mm high at the corners), 9.2 mm across the chamfers on the diagonal |
| Lens (the moving part in the can) | ~5.2 mm across, with plastic round it: keep **6.5 mm** clear over it so the lens moves freely (the user); the opening widens outward for the 120 degree view |
| Enclosure opening | the whole metal can goes through: plain square **8.8 x 8.8 mm**, the usual +0.2 mm on the size (8.6 + 0.2), straight through; the can glued at its height, standing out of the skin 0.5 mm at the skin's highest point, the minimum (the user, 2026-12-16: the lens is not that wide). No corner stop (user, 2026-12-16: "i will glue instead"; on the sloped crater facets only one corner of a stop matching the can's chamfers would have caught). The skin round the can falls away from the lens, out of its 120 degree view |
| Can position | pressed to the board: 5.5 mm from one 24.49 edge, 9.2 mm from the other (5.5 + 8.6 + 9.2 = 23.3, the 23.36 side); the flex runs from the can to its soldered end on the 9.2 side; side to side centred, ~7.65 mm from each short edge (the user; 7.65 + 8.6 + 7.65 = 23.9 against the 24.49 board: 0.6 mm unaccounted, to check) |
| Camera on its flex | can be lifted up to 2.5 mm off the board (the flex allows it; the user) |
| Camera + flex | 17.3 mm long over the outer edges (the can's far edge to the flex's soldered end); the flex 7.8 mm wide where it leaves the camera |
| Mounting holes, centre to centre | 20.73 along the 24.49 edge x 12.33 along the 23.36 edge (222 degree board: 20.8 x 13.5) |

## Placement of the motorised-focus cameras (2026-12-16)

The form has a **camera flat** over each crater's peak since 2026-12-16 (user: "more flatter surface where camera
sticks out", "more area", "keep symmetry"): a plane square to the camera axis, `crater.camera_flat_y_mm` -19.0 in
form_params.json for the bottom, its point twin on the top (form_model.py). It cut 3.9 mm off the old peak (Y -22.88);
the flat was a near-rectangle 17 x 42 mm, 729 mm2. Then (user: "make one side more like trapecia", "keep shorter sides
parallel", no extra face; 2026-12-17 "5 deg wider is ok") `crater.facet_turn` turns the +X crater facet 5.0 deg about
a vertical axis at X 17.31, Z -23.175 (just past the flat's camera-end corner), so the flat widens towards the antenna
end: a trapezoid whose short sides are the same two facets as before, 17.6 mm at the camera end and 21.7 mm at the
antenna end, 828 mm2 (an axis further along the edge brings the turned facet onto the cell cradle's +X tongues). The LED
strip on that facet and its cover twin turned with it about their own centres, then moved on it (base 2.12 mm, cover
3.36 mm) to stay in the facet, under the lens's view line and off the camera. The S3 probe leg leaves the form at the
corner the turn moved (2.1 mm lower, now a straight tube).

`place_af120.py` (build123d venv; ~1 min) searches the bottom camera's pose (the top one is its point twin, both
scored) and writes `af120_poses.json` (enclosure coordinates, mm). Run as
`place_af120.py --board-turn --theta 112.0 --at -0.777 -1.173`. The user's rules, 2026-12-16:

- the can straight out of the flat (axis -Y bottom, +Y top), 0.5 mm out all round, **centred on the flat** (`--at`,
  the flat's centroid) and **turned parallel to its edges** (`--theta` 112.0, the long edges 111.7 / 112.35). Since
  the 2026-12-17 widening the can stays where it was: 1.35 mm from the trapezoid's centroid (X 0.11, Z -0.15) towards
  the camera end, parallel to the unturned long edge (112.35; the turned one 106.7). User, shown the pose: "it is
  perfect dont center" (re-centring at 109.5 deg would have left the board 2.86 mm under the skin);
- the board as deep under the skin as it gets ("thicker plastic, board not visible"); it may tilt under the can and
  turn on its own (`--board-turn`), the flex takes it: 0.2..2.5 mm under each can corner (2.5 = the flex's limit);
- **one orientation** per camera (the can is off-centre on its board; rev 1 J4/J5 are top contact since the bug-005
  rework);
- clear of the main board, USB-C blocks, seam screws (form_model.KEEP), the LED strips, clamps and probe legs.

Result (checked on the real solids: OV5647_AF120_<part>.step from camera_af120.py against the form's skin):

| | Bottom (J4) | Top (J5) |
|---|---|---|
| Board to the outer skin, closest | 3.28 mm | 3.28 mm |
| Can centre X, Z | -0.78, -1.17 | 0.78, -1.03 |
| Can top Y | -19.50 | 35.20 |
| Can turn | 112.0 deg from +X towards +Z: edges parallel to the flat's | the same |
| Board turn (its 24.49 edges) | 111.2 deg (u (-0.361, 0.005, 0.933)): the flex twists 0.8 deg | the same |
| Board tilt under the can | 3.1 deg (normal (0.049, -0.999, 0.025)) | point twin |
| Flex gap under the can corners | 1.99..2.50 mm | 1.99..2.50 mm |
| Can out of the skin | 0.50 mm all round | 0.50 mm |

Fixing: two M2x5 thread-forming screws from the board's back in the hole row next to the can (5.65 / 5.76 mm of
plastic in front of them: the 4.2 mm pilot leaves 1.45 / 1.56), square pegs in the other two holes (4.75 mm in front);
the can glued in its plain 8.8 square. Other kept bodies to the skin: stiffener 3.3, flex 3.5, back parts 4.5, FFC connector 4.8 mm.
Before the flat (2026-12-16, same day): the can turned 112 deg on the crater peak, 0.96 mm over the board, the can
0.5..2.0 mm out on the sloped facets, 12 mm off the old lens spot; with the square on the axes only 0.92 mm, centred
within 0.5 mm of the old spot the board crossed the skin.

## Handling rules (2026-11-11, the first 222 degree unit failed)

- Plug or unplug a camera only with the K230 off (BL616 test firmware `pt_off`, product `k230 off`): the first unit
  sent frames until it was put back in with the K230 running, never after (I2C still answered). Close the connector
  latch gently: J5's plastic broke under repeated swaps.
- Focus by the sharpness number (tests/test030-camera-capture/shot.py), a quarter turn at a time.
