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

Since 2026-12-16 (user) the AF-120 cameras fit **one way round only** (section "Placement of the motorised-focus
cameras" below): turned 180 degrees the off-centre board would cross the skin. What follows is the rule for the old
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
| Enclosure opening | the whole metal can goes through: square **8.8 x 8.8 mm**: the usual +0.2 mm on the size (8.6 + 0.2), the can held by a drop of glue (the user, 2026-12-16); the opening's corners chamfered to match the can's (9.4 mm across on the diagonal, 9.2 + 0.2), so only the can's chamfered top 0.5 mm passes and its square corners below stop on them: the can cannot fall out and stands out of the skin by that 0.5 mm, the minimum (the user: the lens is not that wide), the skin kept out of the 120 degree view cone from the lens |
| Can position | pressed to the board: 5.5 mm from one 24.49 edge, 9.2 mm from the other (5.5 + 8.6 + 9.2 = 23.3, the 23.36 side); the flex runs from the can to its soldered end on the 9.2 side; side to side centred, ~7.65 mm from each short edge (the user; 7.65 + 8.6 + 7.65 = 23.9 against the 24.49 board: 0.6 mm unaccounted, to check) |
| Camera on its flex | can be lifted up to 2.5 mm off the board (the flex allows it; the user) |
| Camera + flex | 17.3 mm long over the outer edges (the can's far edge to the flex's soldered end); the flex 7.8 mm wide where it leaves the camera |
| Mounting holes, centre to centre | 20.73 along the 24.49 edge x 12.33 along the 23.36 edge (222 degree board: 20.8 x 13.5) |

## Placement of the motorised-focus cameras (2026-12-16)

`place_af120.py` (build123d venv; ~1 min) searches the pose in the frozen form, both cameras together, and writes
`af120_poses.json` (enclosure coordinates, mm). The user's rules, 2026-12-16:

- the can only 0.5 mm out of the skin at the skin's outermost point over it (more on the facet's low side), aimed
  straight (axis -Y bottom, +Y top), the two cans' squares **aligned** (one turn for both);
- the board as deep under the skin as it gets ("thicker plastic, board not visible"; 0.74 mm was the floor asked);
- the board may tilt under the can, the flex takes it: 0.2..2.5 mm under each can corner (2.5 = the flex's limit);
- **one orientation** per camera (turned 180 degrees the off-centre board crosses the skin: 0.57 mm for both ways,
  0.96 mm for one; rev 1 J4/J5 are top contact since the bug-005 rework);
- clear of the main board, USB-C blocks, seam screws (form_model.KEEP), the LED strips, clamps and probe legs.

Result (DE search, two seeds agree; checked on the real solids with BRepExtrema):

| | Bottom (J4) | Top (J5) |
|---|---|---|
| Board to the outer skin, closest | 0.96 mm | 0.96 mm |
| Can centre X, Z | 2.81, -12.80 | -2.81, 10.60 |
| Can top Y | -22.50 | 38.20 |
| Turn (camera X axis, the 24.49 edges) | (-0.375, 0, 0.927): 112 deg from +X towards +Z | the same: aligned |
| Board tilt under the can | 1.9 deg (normal (0.032, -0.999, 0.009)) | point-symmetric |
| Flex gap under the can corners | 2.19..2.50 mm | 2.19..2.50 mm |
| Can out of the skin | 0.50..1.99 mm | 0.50..1.99 mm |

The two poses are point-symmetric like the form. Other kept bodies: FFC connector 2.0 mm, back parts 2.2 mm from the
skin.

## Handling rules (2026-11-11, the first 222 degree unit failed)

- Plug or unplug a camera only with the K230 off (BL616 test firmware `pt_off`, product `k230 off`): the first unit
  sent frames until it was put back in with the K230 running, never after (I2C still answered). Close the connector
  latch gently: J5's plastic broke under repeated swaps.
- Focus by the sharpness number (tests/test030-camera-capture/shot.py), a quarter turn at a time.
