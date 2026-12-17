"""Build mechanical/enclosure/base.SLDPRT: the ABS base holding the LEAKCAM main board and the
bottom camera (the motorised-focus AF-120, camera_af120.py). Run on the SolidWorks PC, after clips.py (seam lip, seam screws), through the solidworks-mcp run_python tool (it provides
sw, get, nothing, byref_int).

Base coordinates (mm, SolidWorks works in metres):
  main board (MIFA.step x, y, z) -> X = x - 42.25, Y = -z, Z = y - 32.5
    the board's top layer and USB-C connectors face the base (-Y); board top face at Y 0, back at 1.6;
    camera end (y 0) at -Z, antenna end (y 65) at +Z
  bottom camera: its pose from mechanical/camera/af120_poses.json (camera_af120.py cuts it: camera_base.step)
Top Plane sketch (x, y) = model (X, -Z). Every feature's face box is printed next to what it should be.

Assembly: the camera's can through its plain square opening from inside, glued at its height (no stop), the board
onto its two pegs and two M2x5 thread-forming screws from its back (camera_af120.py); flex from the
camera connector to the camera end, 180 degree loop up into J5 (the J4 flex shares that shaft; the route from the AF-120's
connector is still open, 2026-12-16); the board goes straight down, the cell cradle on it, fixed together
by one M2x10 screw (Ø2.6 hole; S2 is 2.19 mm from its centre, so the head is at most Ø4: ISO 7380 M2,
Ø3.5); the cover's ribs hold the board's antenna end down.

Openings: only USB-C 1 (USBC1, +X side: power, charging, K230 flashing) is open to the outside. USB-C 2 (USBC2, -X,
the CH340X debug console) is buried behind the closed skin since 2026-10-23 (user): the K230 console runs over the
BL616 link to PR1's USB (firmware/CONSOLE.md), nothing needs that port from outside (USB_OPEN below). base.SLDPRT
still has its mouth until this script runs again on the SolidWorks PC.
"""
M = 0.001
PATH = r"C:\hw\LEAKCAM\mechanical\enclosure\base.SLDPRT"

PARTING = 4.7             # top face, where the cover sits: the probe wires' centre height
OUTER_X = 19.55           # side faces: 0.8 mm in front of the USB-C receptacles (MacBook-style ports)
POCKET_X = 18.45          # the seam's ring (rebate for the cover's lip): as designed for the 36.5 board
BOARD_X = 18.65           # board pocket: 0.2 each side of the board as made (36.9 x 64.9 measured, 36.5 x 65 designed)
LOOP_END = -37.5
LOOP_FLOOR, FLEX_RAMP = -9.5, (-30.0, -17.9)          # the flex loop's floor (the form is low at the end), ramp Z
OLD_CONN_Z, OLD_CONN_Y = -16.6, -9.49                   # where the old (B0370) camera's connector was: the flex channel
                                                        # still ends there; the AF-120's connector route is open (2026-12-16)
CAMERA_STEP = r"C:\hw\LEAKCAM\mechanical\enclosure\camera_{}.step"   # camera_af120.py: pocket, can way, flex, pilot
BOARD_HOLE = (-15.64, -6.64)                           # main board Ø2.6 hole (26.61, 25.86)
RIB_IN = 3.0              # ribs reach 3 mm in under the board
RIBS = {-1: [0.55, 58.0], 1: [0.65]}            # board y of the 2 mm ribs, per long edge (free
                                                       # of top-side parts; +X 59.5 removed 2026-10-26:
                                                       # the S3 bore crosses it, fit Sketch38-39)
# USB-C receptacles (TYPE-C-31-M-12): wall side, mouth centre Z, front face X. Each sits in a notch in
# the pocket wall (open upwards: the board goes straight down), its front
# 0.05 from a 0.8 mm skin with a stadium like its mouth; the plug's overmold stops on the flat side
USB = [(-1, -14.30, -18.73), (1, -12.06, 18.61)]         # USBC2 (x 23.52), USBC1 (x 60.86)
# Only USBC1 gets a mouth and a plug way (2026-10-23, user): USBC2 (the CH340X debug console) is not used any more -
# the K230 console runs over the BL616 link to PR1's USB (firmware/CONSOLE.md) - so it stays buried behind the closed
# 0.8 mm skin. Its notch (the receptacle's room in the pocket wall) and its shell pad (a board support) stay.
USB_OPEN = {1}                                           # wall sides (s) whose receptacle has an opening
USB_Y = -1.65
PLUG_OVERMOLD = (13.1 + 0.8, 6.7 + 0.8)                 # USB-C cable plug overmold (usb/USB_Type-C_Plug), free fit


for d in get(sw, "GetDocuments") or ():
    if get(d, "GetTitle").lower().startswith("base"):
        sw.CloseDoc(get(d, "GetTitle"))
model = sw.NewDocument(sw.GetUserPreferenceStringValue(8), 0, 0, 0)
sm, fm, ext = model.SketchManager, model.FeatureManager, model.Extension


def sketch(rects=(), circles=()):
    model.ClearSelection2(True)
    assert ext.SelectByID2("Top Plane", "PLANE", 0, 0, 0, False, 0, nothing(), 0)
    sm.InsertSketch(True)
    for x0, z0, x1, z1 in rects:
        sm.CreateCornerRectangle(x0 * M, -z0 * M, 0, x1 * M, -z1 * M, 0)
    for x, z, r in circles:
        sm.CreateCircleByRadius(x * M, -z * M, 0, r * M)
    sm.InsertSketch(True)


def boss(sd, down, d1, d2=0):        # Dir (third) False: first direction +Y
    return fm.FeatureExtrusion3(sd, False, down, 0, 0, d1 * M, d2 * M, False, False, False, False, 0, 0,
                                False, False, False, False, True, True, True, 0, 0, False)


def cut(sd, t1, d1, t2=0, d2=0, up=False, t0=0, start=0, flip_start=False):   # first direction -Y
    return fm.FeatureCut4(sd, False, up, t1, t2, d1 * M, d2 * M, False, False, False, False, 0, 0,
                          False, False, False, False, False, True, True, False, False, False,
                          t0, start * M, flip_start, False)


def down(depth):                    # from Y 0 down to -depth (above Y 0 is open pocket there)
    return cut(True, 0, depth)


def below(y):                       # from Y y (< 0) down through the floor
    return cut(True, 1, 0, t0=3, start=-y, flip_start=True)


def span(y0, y1=None):              # cut from Y y0 up to y1, or up through the top
    t1, d = (1, 0) if y1 is None else (0, y1 - y0)
    return fm.FeatureCut4(True, False, True, t1, 0, d * M, 0, False, False, False, False, 0, 0,
                          False, False, False, False, False, True, True, False, False, False,
                          3, y0 * M, False, False)


def rrect(z, y, wz, hy, r):         # Right Plane profile: sketch (u, v) = model (-Z, Y)
    u, v, a, b = -z, y, wz / 2, hy / 2
    r = min(r, a, b)
    L = lambda p, q: sm.CreateLine(p[0] * M, p[1] * M, 0, q[0] * M, q[1] * M, 0)
    A = lambda c, p, q: sm.CreateArc(c[0] * M, c[1] * M, 0, p[0] * M, p[1] * M, 0, q[0] * M, q[1] * M, 0, 1)
    if a - r > 1e-6:
        L((u - a + r, v - b), (u + a - r, v - b)); L((u + a - r, v + b), (u - a + r, v + b))
    if b - r > 1e-6:
        L((u + a, v - b + r), (u + a, v + b - r)); L((u - a, v + b - r), (u - a, v - b + r))
    A((u + a - r, v - b + r), (u + a - r, v - b), (u + a, v - b + r))
    A((u + a - r, v + b - r), (u + a, v + b - r), (u + a - r, v + b))
    A((u - a + r, v + b - r), (u - a + r, v + b), (u - a, v + b - r))
    A((u - a + r, v - b + r), (u - a, v - b + r), (u - a + r, v - b))


def side_cut(name, profile, x0, x1, expect):     # a profile on the Right Plane, cut through X x0..x1
    model.ClearSelection2(True)
    assert ext.SelectByID2("Right Plane", "PLANE", 0, 0, 0, False, 0, nothing(), 0)
    sm.InsertSketch(True)
    profile()
    sm.InsertSketch(True)
    if x0 >= 0:
        up, start, flip = True, x0, False
    else:
        up, start, flip = False, -x1, True
    f = fm.FeatureCut4(True, False, up, 0, 0, (x1 - x0) * M, 0, False, False, False, False, 0, 0,
                       False, False, False, False, False, True, True, False, False, False,
                       3, start * M, flip, False)
    if f is None:
        raise RuntimeError(f"{name}: feature failed")
    f.Name = name
    print(f"{name:26s} {fbox(f)}  expect {expect}")


def fbox(f):
    bs = [[round(v * 1000, 2) for v in get(face, "GetBox")] for face in (get(f, "GetFaces") or ())]
    if not bs:          # a boss wholly inside the solid owns no faces (2026-10-25: a weld after the legs moved last)
        return "no faces of its own: absorbed, already solid there"
    return [min(b[i] for b in bs) for i in range(3)] + [max(b[i] for b in bs) for i in range(3, 6)]


def feature(name, geo, make, expect):
    sketch(**geo)
    f = make()
    if f is None:
        raise RuntimeError(f"{name}: feature failed")
    f.Name = name
    print(f"{name:26s} {fbox(f)}  expect {expect}")


ribs = []
for side, ys in RIBS.items():
    for y in ys:
        z0, z1 = max(y - 32.5 - 1.0, -32.8), y - 32.5 + 1.0                # 2 mm: no thin standing ribs
        ribs.append((-BOARD_X, z0, -18.25 + RIB_IN, z1) if side < 0 else (18.25 - RIB_IN, z0, BOARD_X, z1))

sm.AddToDB = True
form_start("base")
cut_bodies(LEGS_STEP.replace("legs_", "pocket_").format("base"), "Board pocket")   # X +-18.65 Y -4..4.7 Z +-32.8, round
                                                       # the LED clamp bosses (form_model.py: clamp 3's reaches into it)
feature("USB-C receptacle notches", dict(rects=[(front - 0.05, zc - 4.6, -BOARD_X + 0.01, zc + 4.6) if s < 0 else
                                                 (BOARD_X - 0.01, zc - 4.6, front + 0.05, zc + 4.6) for s, zc, front in USB]),
        lambda: span(-3.4), "fronts 0.05 from the skin, open upwards for the board going in")
for s, zc, front in (u for u in USB if u[0] in USB_OPEN):
    face = front + 0.05 * s
    side_cut(f"USB-C mouth {'USBC2' if s < 0 else 'USBC1'}", lambda: rrect(zc, USB_Y, 9.1, 3.5, 1.75),
             *sorted((face - 0.3 * s, (OUTER_X + 0.1) * s)), f"stadium 9.1 x 3.5 at Z {zc} Y {USB_Y}, old wall {OUTER_X - abs(face):.2f}")
    side_cut(f"USB-C plug way {'USBC2' if s < 0 else 'USBC1'}", lambda: rrect(zc, USB_Y, PLUG_OVERMOLD[0], PLUG_OVERMOLD[1], PLUG_OVERMOLD[1] / 2),
             *sorted((OUTER_X * s, SKIN_OUT * s)), f"the cable plug's overmold in from the skin to its stop at X {OUTER_X}")
f = top_span(rects=[(-8.73, LOOP_END, 7.27, -32.5)], ya=-9.5, yb=PARTING + 0.1)   # inside: the end wall stays closed
f.Name = "J4 flex notch"
print(f"{f.Name:26s} {fbox(f)}  expect Y -9.5..{PARTING}: one shaft from the flex loop up to the cover's J4 riser")
cut_bodies(CAMERA_STEP.format("base"), "Camera (AF-120)")   # its seat is kept by the hollow (form_model.py)
FLEX_X0 = -8.7            # the channel's -X side (was -9.1, as the cover's J4 riser): 1.2 to the -X camera-end seam screw's
                          # counterbore (r 1.9 at X -11.8; 2026-12-17 thin-wall audit), still past the J4 notch (-8.73)
feature("Flex channel and loop", dict(rects=[(FLEX_X0, LOOP_END, 8.4, FLEX_RAMP[0])]), lambda: down(-LOOP_FLOOR),
        f"Y {LOOP_FLOOR} Z {LOOP_END}..{FLEX_RAMP[0]}")
rp_feature("Flex channel ramp", [(FLEX_RAMP[0], 0.1), (FLEX_RAMP[0], LOOP_FLOOR), (FLEX_RAMP[1], OLD_CONN_Y),
                                 (OLD_CONN_Z, OLD_CONN_Y), (OLD_CONN_Z, 0.1)], FLEX_X0, 8.4, False,
           f"down to the old camera's connector, Y {OLD_CONN_Y} at Z {FLEX_RAMP[1]}")
feature("Board support pad", dict(rects=[(8.55, -32.8, 16.25, -30.8)]), lambda: boss(True, True, 4.0),
        "X 8.55..16.25 Y -4..0 Z -32.8..-31.1")
feature("Board ribs", dict(rects=ribs), lambda: boss(True, True, 4.0), f"{len(ribs)} ribs Y -4..0")
seam_base_features(POCKET_X, *SEAM_Z)
# the camera end: the board pocket ends at Z -32.8, the seam's ring at -33.6 (the cover's cell pocket): the 0.8 rim between them
# stood 1.2 above the rebate's floor (2026-12-17 thin-wall audit): off down to that floor, the lip's inner face is free there
# (not over the +X leg bore, clips.py CAM_LEG_LIP_GAP: no lip there, the rim and the filled rebate stay over the bore)
tp_feature("Seam rim off at the camera end", [(-POCKET_X + 0.01, SEAM_Z[0] - 0.01, CAM_LEG_LIP_GAP[0], -32.79)],
           PARTING - REBATE_H, PARTING + 0.1, False, "Y 3.5..4.7 Z -33.6..-32.8", optional=True)
plug_features("base", OUTER_X)
seam_screw_base_features(-SKIN_OUT)
# board supports on the floor (Y -4): the USB-C receptacles' shell pads, the board screw's boss and its
# pilot, a rib at board y 38.9
CX0 = 13.37
for nm, r in (("USBC1 shell pad", (CX0, -15.2, 17.25, -7.9)), ("USBC2 shell pad", (-17.25, -17.4, -CX0, -10.1))):
    f = top_span(rects=[r], ya=-4.01, yb=-3.25, boss=True); f.Name = nm
    print(f"{nm:26s} {fbox(f)}")
RIB_Z = 38.9 - 32.5
f = top_span(rects=[(-BOARD_X, RIB_Z - 1.0, -15.25, RIB_Z + 1.0)], ya=-4.01, yb=0.0, boss=True); f.Name = "Board rib, y 38.9"   # 2 mm, from the side
f = top_span(rects=[(-BOARD_X, BOARD_HOLE[1] - 2.0, BOARD_HOLE[0] + 2.0, BOARD_HOLE[1] + 2.0)], ya=-4.01, yb=0.0, boss=True)
f.Name = "Board screw boss"                             # square, out to the pocket's side (prints from the wall)
f = top_span(circles=[(*BOARD_HOLE, 0.8)], ya=-3.3, yb=0.1); f.Name = "Board screw pilot"     # its block starts at -4.5:
# 1.2 under it (was from -3.5: 1.0, 2026-12-17 audit); the M2x8's tip at Y -2.65
print(f"{'Board screw boss':26s} {fbox(f)}  M2x8 thread-forming through the cradle and the board")
form_trim("base")
leds_cut("base")
shell_cut("base")
solid_fills("base")
# welds (fit 2026-10-25, the user's own sketches and extrudes): areas that must be one solid for stability, added after
# every cut and the hollow, a little past the marked faces so they bond to both neighbours
fp_feature("Weld: camera-end wall to the S1 cut", [(16.25, -0.42), (16.25, -8.41), (23.86, -6.76), (22.81, -1.44), (19.99, 0.81)],
           -33.95, -32.8, True, "the camera-end wall below the S1 run thickened to the S1 cut's end (fit Sketch40)")
rp_feature("Weld: antenna-end screw block", [(32.2, -6.5), (34.85, -5.95), (34.75, -5.28), (34.73, -5.19), (32.8, 1.01), (32.2, -4.0)],
           14.85, 16.27, True, "the gap between the +X antenna-end screw block and the wall closed (fit Sketch32-35)")
# no weld by the S1 plug (fit 2026-10-27): the cut_keep of fit Sketch41 trims the pocket's clearance corner, 0.66 from
# the USB-C plug way; a weld there filled the plug way's round end
# the probe legs last (fit 2026-10-25 Sketch37: the camera-end weld, added after them, closed the S1 leg's round channel
# with a 1.15 mm wall): the channels run round through every fill and weld
legs_cut("base")
sm.AddToDB = False

print("part box:", [round(v * 1000, 2) for v in model.GetPartBox(True)])
err, warn = byref_int(), byref_int()
print("saved:", ext.SaveAs(PATH, 0, 1, nothing(), err, warn), err.value)

